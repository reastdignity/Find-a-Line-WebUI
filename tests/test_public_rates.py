"""Database connections of the queue, the accounts and the audit log (jobs.py, accounts.py, audit.py): each use
opens one and closes it; the favourites lists (GET /api/favourites, GET /api/runs/<run>/favourites): their answers,
how many of them are built at once and the rate of the two requests; the rate of changes (favourites, folders, rigs,
share links, run names); "run again" and the estimate against their rates; a search or quick request stored when its
user is blocked; the OSM regions' index, read by the web from the cache and fetched by the worker."""

import ast
import asyncio
import contextlib
import json
import os
import shutil
import sqlite3
import sys
import threading
import time

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import accounts as ac  # noqa: E402
import audit  # noqa: E402
import jobs as jb  # noqa: E402
import messages  # noqa: E402
import runs as rn  # noqa: E402
import web  # noqa: E402

pytest.importorskip("httpx2")
from fastapi.testclient import TestClient  # noqa: E402
from test_public import (URL, _clients, _hold_rate_clock, _public_app, account_settings,  # noqa: E402,F401
                         providers, settings)

MODULES = ("jobs.py", "accounts.py", "audit.py")


class Opened(list):
    """The connections opened, in order, and the database file of each."""

    def __init__(self):
        super().__init__()
        self.paths = []

    def of(self, name: str) -> int:
        """How many were opened on the database file `name` (jobs.sqlite)."""
        return sum(1 for path in self.paths if os.path.basename(str(path)) == name)


@contextlib.contextmanager
def counted_connections(monkeypatch):
    """Every connection sqlite3.connect opens while the block runs, in a list (the sqlite3 module's own connect
    wrapped, so jobs, accounts and audit open theirs through it)."""
    opened = Opened()
    real = sqlite3.connect

    def connect(*args, **kwargs):
        db = real(*args, **kwargs)
        opened.append(db)
        opened.paths.append(args[0] if args else kwargs.get("database"))
        return db
    monkeypatch.setattr(sqlite3, "connect", connect)
    try:
        yield opened
    finally:
        monkeypatch.setattr(sqlite3, "connect", real)


def is_closed(db: sqlite3.Connection) -> bool:
    """A closed connection refuses every statement (ProgrammingError); an open one answers."""
    try:
        db.execute("SELECT 1")
    except sqlite3.ProgrammingError:
        return True
    return False


def read(path: str, query: str, args=()):
    """One value read through a connection of its own (what another process sees: only committed rows)."""
    db = sqlite3.connect(path)
    try:
        return db.execute(query, args).fetchone()
    finally:
        db.close()


# --- Part 1: every use of a connection closes it ---

def test_connections_closed_after_each_use(tmp_path, account_settings, monkeypatch):
    """The public methods of the queue, the accounts and the audit log leave no connection open, on success and when
    they raise."""
    with counted_connections(monkeypatch) as opened:
        jobs = jb.Jobs(str(tmp_path), public=True)
        users = ac.Accounts(str(tmp_path), account_settings)
        log = audit.Audit(str(tmp_path))
        user = users.sign_in("github", "11", "a")
        users.set_unlimited(user.id, False)
        users.user(user.id)
        users.listing()
        token, _ = users.new_session(user.id)
        assert users.session(token)[0].id == user.id
        users.end_session(token)
        jobs.add_run("2026-10-01_100000_A_00000000000000aa", user.id, 100)
        jobs.run("2026-10-01_100000_A_00000000000000aa")
        jobs.set_visibility("2026-10-01_100000_A_00000000000000aa", "demo")
        jobs.demo_runs()
        jobs.folders(user.id)
        jobs.favourites(user.id)
        jobs.rigs(user.id)
        jobs.worker_alive()
        jobs.last_seq(user.id)
        jobs.events(0, user_id=user.id)
        report = jobs.add_report(user.id, "other", "text", {})
        jobs.set_report_status(report, "done")
        with pytest.raises(KeyError):
            jobs.set_report_status(report + 1, "done")  # raises inside its connection's block
        with pytest.raises(KeyError):
            jobs.delete_report(report + 1)
        with pytest.raises(ValueError):
            users.set_status(user.id, "unknown")
        log.log("favourite", user.id, "x", {"line": "1"})
        log.entries(user.id)
        log.purge()
    assert len(opened) > 20
    left = [i for i, db in enumerate(opened) if not is_closed(db)]
    assert not left, f"{len(left)} of {len(opened)} connections left open (the opening order: {left[:10]})"


def test_writes_committed_before_the_connection_closes(tmp_path, account_settings):
    """A method that writes commits before it closes its connection: what it wrote is there for another
    connection, one method of each module."""
    jobs = jb.Jobs(str(tmp_path), public=True)
    jobs.add_run("2026-10-01_100000_A_00000000000000aa", 7, 123)
    jobs.set_visibility("2026-10-01_100000_A_00000000000000aa", "demo")
    assert read(jobs.path, "SELECT bytes, visibility FROM runs WHERE run_id = ?",
                ("2026-10-01_100000_A_00000000000000aa",)) == (123, "demo")
    users = ac.Accounts(str(tmp_path), account_settings)
    user = users.sign_in("github", "11", "a")
    users.set_unlimited(user.id, True)
    assert read(users.path, "SELECT unlimited FROM users WHERE id = ?", (user.id,)) == (1,)
    log = audit.Audit(str(tmp_path))
    log.log("favourite", user.id, "run", {"line": "1"})
    assert read(log.path, "SELECT action, user_id FROM audit") == ("favourite", user.id)


def _opening_call(node: ast.AST) -> bool:
    """A call that opens a connection: sqlite3.connect(...) or <anything>._db()."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    return isinstance(func, ast.Attribute) and (
        func.attr == "_db" or (func.attr == "connect" and isinstance(func.value, ast.Name) and func.value.id == "sqlite3"))


def _closes(statement: ast.stmt, name: str) -> bool:
    """A try statement whose finally block calls <name>.close()."""
    return isinstance(statement, ast.Try) and any(
        isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "close"
        and isinstance(n.func.value, ast.Name) and n.func.value.id == name
        for s in statement.finalbody for n in ast.walk(s))


def unclosed_openings(source: str) -> list:
    """The lines of the calls that open a connection in a way that does not close it. Allowed: inside a function
    named `_db` (the opener itself, which hands the connection to its caller); `with contextlib.closing(<call>) as
    db:`; `db = <call>` with the next statement a `try:` whose `finally:` calls `db.close()`. Anything else, such as
    `with self._db() as db:` (it commits, it does not close), is listed."""
    tree = ast.parse(source)
    allowed = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "_db":
            allowed.update(id(n) for n in ast.walk(node) if _opening_call(n))
        if isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                expr = item.context_expr
                if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute) and \
                        expr.func.attr == "closing" and expr.args and _opening_call(expr.args[0]):
                    allowed.add(id(expr.args[0]))
        for field in ("body", "orelse", "finalbody"):
            body = getattr(node, field, None)
            if not isinstance(body, list):
                continue
            for statement, after in zip(body, body[1:]):
                if isinstance(statement, ast.Assign) and len(statement.targets) == 1 and \
                        isinstance(statement.targets[0], ast.Name) and _opening_call(statement.value) and \
                        _closes(after, statement.targets[0].id):
                    allowed.add(id(statement.value))
    return sorted(n.lineno for n in ast.walk(tree) if _opening_call(n) and id(n) not in allowed)


def test_every_connection_closes_in_the_source():
    """jobs.py, accounts.py and audit.py open every connection in a form that closes it. A new method writes
    `with self._use() as db:` (a connection committed at the end, rolled back on an error, then closed), `with
    self._write() as db:` in jobs.py (one BEGIN IMMEDIATE transaction), or `db = self._db()` followed at once by
    `try: ... finally: db.close()`; never `with self._db() as db:`, which commits and leaves the connection open."""
    found = {}
    for name in MODULES:
        with open(os.path.join(REPO, name), encoding="utf-8") as f:
            lines = unclosed_openings(f.read())
        if lines:
            found[name] = lines
    assert not found, f"connections opened without being closed, by line: {found}"


def test_the_source_check_tells_the_forms_apart():
    """The check above lists the open forms and passes the closing ones."""
    source = '''
import contextlib, sqlite3
class A:
    def _db(self):
        return sqlite3.connect("x")
    def bad(self):
        with self._db() as db:
            db.execute("SELECT 1")
    def bad_too(self):
        return self._db().execute("SELECT 1").fetchone()
    def bad_late(self):
        db = self._db()
        db.execute("SELECT 1")
        try:
            pass
        finally:
            db.close()
    def good(self):
        with contextlib.closing(self._db()) as db:
            db.execute("SELECT 1")
    def good_too(self):
        db = self._db()
        try:
            db.execute("SELECT 1")
        finally:
            db.close()
'''
    assert unclosed_openings(source) == [7, 10, 12]


# --- The favourites lists: a site with runs of two users ---

RUN_A = "2026-10-01_100000_A_00000000000000aa"  # a's
RUN_N = "2026-10-02_100000_N_00000000000000bb"  # a's, its name in other scripts
RUN_D = "2026-10-03_100000_D_00000000000000cc"  # b's, a demo run
RUN_X = "2026-10-04_100000_X_00000000000000dd"  # b's, a demo run no more
RUN_G = "2026-10-05_100000_G_00000000000000ee"  # a's, its folder gone
RUN_B = "2026-10-06_100000_B_00000000000000ff"  # b's, private
RUN_Z = "2026-10-07_100000_Z_0000000000000011"  # b's, a demo run whose run.json names RUN_X (a folder copied by hand)
NAMES = {RUN_A: "A's run", RUN_N: "Łańcuch nad doliną – szlak ✓ 山", RUN_D: "B's demo", RUN_X: "B's old demo",
         RUN_G: "Gone", RUN_B: "B's run", RUN_Z: "B's copied folder"}
OWNERS = {RUN_A: "a", RUN_N: "a", RUN_D: "b", RUN_X: "b", RUN_G: "a", RUN_B: "b", RUN_Z: "b"}
VALUES = {"len": 120.123456, "clr": 25.5, "clrN": None, "e1": 1200.5, "e2": 1210.25, "over": False, "water": 0.0,
          "filled": 0.0, "hmax": 40.5, "hmean": None, "highPct": 50.0, "angle1": 60.0, "angle2": None, "prom1": 30.0,
          "prom2": 28.0, "drop1": None, "drop2": 45.0}
LIFTED = {**VALUES, "lift_needed": 0.75, "lift_no_zone": 3.5, "access1": 2, "access2": 0}


def key(i: int) -> str:
    return f"49.{i:07d},19.1234567,49.{i:07d},19.1244567"


def add_runs(data_dir, jobs, ids, runs):
    for run_id in runs:
        folder = data_dir / "runs" / run_id
        folder.mkdir(parents=True)
        (folder / "run.json").write_text(json.dumps({"id": run_id, "name": NAMES.get(run_id, run_id),
                                                     "created": "2026-10-01T10:00:00+00:00"}, ensure_ascii=False),
                                         encoding="utf-8")
        jobs.add_run(run_id, ids[OWNERS.get(run_id, "a")], 100)


@pytest.fixture
def site(tmp_path, settings, account_settings, providers):
    """A public app with runs of a and b and favourites of both: in their own runs, in a demo run, in a run that
    is a demo no more, in a run whose folder is gone, in a demo run whose run.json names the run that is a demo no
    more, in a folder, with and without the optional values."""
    app = _public_app(tmp_path, settings, account_settings, providers)
    people = _clients(app, tmp_path, account_settings, ("a", "b", "admin"))
    ids = {who: client.user_id for who, client in people.items()}
    jobs = app.state.jobs
    add_runs(tmp_path, jobs, ids, list(NAMES))
    jobs.set_visibility(RUN_D, "demo")
    jobs.set_visibility(RUN_X, "demo")
    jobs.set_visibility(RUN_Z, "demo")
    (tmp_path / "runs" / RUN_Z / "run.json").write_text(json.dumps({"id": RUN_X, "name": NAMES[RUN_Z],
                                                                    "created": "2026-10-07T10:00:00+00:00"}))
    folder = jobs.add_folder(ids["a"], "Tatry ✓")
    jobs.add_folder(ids["a"], "Pieniny", folder)
    n = iter(range(1000))
    for run_id, data, in_folder in ((RUN_A, VALUES, None), (RUN_A, LIFTED, folder), (RUN_N, VALUES, None),
                                    (RUN_D, LIFTED, None), (RUN_X, VALUES, folder), (RUN_G, VALUES, None),
                                    (RUN_N, LIFTED, folder), (RUN_A, VALUES, None), (RUN_Z, VALUES, None)):
        jobs.set_favourite(ids["a"], run_id, key(next(n)), data, in_folder)
    for run_id in (RUN_D, RUN_B, RUN_A, RUN_B):  # RUN_A: marked by b while it was a demo
        jobs.set_favourite(ids["b"], run_id, key(next(n)), VALUES)
    jobs.set_visibility(RUN_X, "private")
    shutil.rmtree(tmp_path / "runs" / RUN_G)
    users = ac.Accounts(str(tmp_path), account_settings)
    return {"app": app, "people": people, "ids": ids, "jobs": jobs, "users": users, "runs": str(tmp_path / "runs"),
            "folder": folder}


def old_listing(jobs, user, runs_dir) -> dict:
    """GET /api/favourites as it was built before (the reference): each favourite's run asked on its own, `data`
    parsed and written again."""
    def may_open(run_id):
        if not web.SAFE_PART.fullmatch(run_id) or not os.path.isfile(os.path.join(runs_dir, run_id, "run.json")):
            return False
        row = jobs.run(run_id)
        return row is not None and (row["visibility"] == "demo" or (
            user is not None and user.approved and (row["user_id"] == user.id or user.admin)))
    found = [f for f in jobs.favourites(user.id) if may_open(f["run_id"])]
    meta = {r["id"]: r for r in rn.list_runs(runs_dir, {f["run_id"] for f in found})}
    return {"favourites": [{**f, "run_name": meta[f["run_id"]].get("name", f["run_id"]),
                            "run_created": meta[f["run_id"]].get("created", "")}
                           for f in found if f["run_id"] in meta],
            "folders": jobs.folders(user.id)}


def _signed(client) -> dict:
    """A person's headers for requests through another client (the cookie as a header)."""
    return {**client.headers, "cookie": f"{ac.SESSION_COOKIE}={client.cookies.get(ac.SESSION_COOKIE)}"}


def strict(body: bytes):
    """The body as a browser's JSON.parse reads it: NaN and Infinity refused."""
    def refuse(name):
        raise ValueError(f"not JSON: {name}")
    return json.loads(body, parse_constant=refuse)


def test_favourites_list_as_before(site):
    """GET /api/favourites answers what it answered before, parsed: the same favourites with the same values
    (optional ones present or absent as stored), newest first, without those of runs the user may no longer open
    (no longer a demo, folder gone, another's; none through a run.json that names another run), with the run's
    name and date, and the user's folders."""
    for who in ("a", "b", "admin"):
        answer = site["people"][who].get("/api/favourites")
        assert answer.status_code == 200 and answer.headers["content-type"] == "application/json"
        assert strict(answer.content) == old_listing(site["jobs"], site["users"].user(site["ids"][who]), site["runs"])
    listed = strict(site["people"]["a"].get("/api/favourites").content)
    assert [f["run_id"] for f in listed["favourites"]] == [RUN_A, RUN_N, RUN_D, RUN_N, RUN_A, RUN_A]
    assert {f["run_name"] for f in listed["favourites"]} == {NAMES[RUN_A], NAMES[RUN_N], NAMES[RUN_D]}
    assert [sorted(f["data"]) == sorted(LIFTED) for f in listed["favourites"]] == [False, True, True, False, True,
                                                                                    False]
    assert [f["folder_id"] for f in listed["favourites"]].count(site["folder"]) == 2
    assert [f["name"] for f in listed["folders"]] == ["Pieniny", "Tatry ✓"]
    assert [f["run_id"] for f in strict(site["people"]["b"].get("/api/favourites").content)["favourites"]] == [
        RUN_B, RUN_B, RUN_D]


def test_favourites_lists_open_few_connections(tmp_path, settings, account_settings, providers, monkeypatch):
    """One request of either list opens the same small number of connections to jobs.sqlite whatever the number
    of favourites and runs: 30 favourites over 3 runs as many as 3 of 1 run."""
    app = _public_app(tmp_path, settings, account_settings, providers)
    people = _clients(app, tmp_path, account_settings, ("a", "b"))
    ids = {who: client.user_id for who, client in people.items()}
    jobs = app.state.jobs
    add_runs(tmp_path, jobs, ids, [RUN_A, RUN_N, RUN_G, RUN_B])
    for i in range(30):
        jobs.set_favourite(ids["a"], (RUN_A, RUN_N, RUN_G)[i % 3], key(i), VALUES)
    for i in range(3):
        jobs.set_favourite(ids["b"], RUN_B, key(i), VALUES)
    counts = {}
    for who, path in (("a", "/api/favourites"), ("b", "/api/favourites"), ("a", f"/api/runs/{RUN_A}/favourites"),
                      ("b", f"/api/runs/{RUN_B}/favourites")):
        with counted_connections(monkeypatch) as opened:
            answer = people[who].get(path)
        assert answer.status_code == 200
        counts[(who, path)] = opened.of("jobs.sqlite")
    assert len(strict(people["a"].get("/api/favourites").content)["favourites"]) == 30
    assert counts[("a", "/api/favourites")] == counts[("b", "/api/favourites")] <= 3, counts
    assert counts[("a", f"/api/runs/{RUN_A}/favourites")] == counts[("b", f"/api/runs/{RUN_B}/favourites")] <= 3


def test_the_list_and_the_run_agree_on_access(site):
    """A favourite's run is in the list exactly when its user may open the run (its own route answers 200, not
    404): the list and `may_open` keep one rule."""
    for who in ("a", "b", "admin"):
        client = site["people"][who]
        listed = {f["run_id"] for f in strict(client.get("/api/favourites").content)["favourites"]}
        marked = {f["run_id"] for f in site["jobs"].favourites(site["ids"][who])}
        for run_id in marked:
            opens = client.get(f"/api/runs/{run_id}/favourites").status_code
            assert opens in (200, 404)
            # RUN_Z opens, but its run.json names another run: its favourites are left out, as before
            assert (run_id in listed) == (opens == 200 and run_id != RUN_Z), (who, run_id, opens)
    assert RUN_Z in {f["run_id"] for f in site["jobs"].favourites(site["ids"]["a"])}
    # the administrator opens every run with a row and a folder, so b's favourites of a's run are listed for none
    admin = site["people"]["admin"]
    assert admin.get(f"/api/runs/{RUN_X}/favourites").status_code == 200
    assert admin.get(f"/api/runs/{RUN_G}/favourites").status_code == 404


def test_stored_values_the_page_cannot_read(site, monkeypatch):
    """A favourite whose stored values are no JSON a browser reads (NaN, Infinity: Python writes and reads them;
    a broken text; a value followed by a NUL and more) is left out of GET /api/favourites, which stays JSON for the rest; before, the whole list
    failed for such a row (its rendering refuses NaN, its reading the broken text). The run's own list reads no
    values and lists the line."""
    jobs, a = site["jobs"], site["ids"]["a"]
    texts = {key(900): json.dumps({**VALUES, "len": float("nan")}), key(901): json.dumps({**VALUES, "clr": float("inf")}),
             key(902): '{"len": 1.0, "clr"', key(903): "", key(904): '{"len": 1.0}\x00{"more": 1}'}
    db = sqlite3.connect(jobs.path)
    db.executemany("INSERT INTO favourites (user_id, run_id, line, data, created, folder_id) VALUES (?, ?, ?, ?, ?, "
                   "NULL)", [(a, RUN_A, line, text, f"2026-12-0{i + 1}T00:00:00+00:00")
                             for i, (line, text) in enumerate(texts.items())])
    db.commit()
    db.close()
    answer = site["people"]["a"].get("/api/favourites")
    assert answer.status_code == 200
    listed = strict(answer.content)["favourites"]
    assert len(listed) == 6 and not {f["line"] for f in listed} & set(texts)
    lines = site["people"]["a"].get(f"/api/runs/{RUN_A}/favourites").json()["lines"]
    assert set(texts) <= set(lines)
    # what the list did before with such rows: no answer at all
    with pytest.raises(ValueError):
        old_listing(jobs, site["users"].user(a), site["runs"])  # the broken text
    db = sqlite3.connect(jobs.path)
    db.execute("DELETE FROM favourites WHERE line IN (?, ?, ?)", (key(902), key(903), key(904)))
    db.commit()
    db.close()
    with pytest.raises(ValueError):  # NaN: Starlette's JSONResponse renders with allow_nan=False
        json.dumps(old_listing(jobs, site["users"].user(a), site["runs"]), allow_nan=False)


def test_the_list_is_built_in_a_thread(site, monkeypatch):
    """The lists' reading of the runs (runs.read_meta may sleep) runs in a pool thread, never on the event loop."""
    seen = []
    real = rn.read_meta

    def read_meta(path):
        try:
            asyncio.get_running_loop()
            seen.append("loop")
        except RuntimeError:
            seen.append("thread")
        return real(path)
    monkeypatch.setattr(rn, "read_meta", read_meta)
    with TestClient(site["app"], base_url=URL) as client:
        assert client.get("/api/favourites", headers=_signed(site["people"]["a"])).status_code == 200
    assert seen and set(seen) == {"thread"}


def test_run_favourites_as_before(site):
    """GET /api/runs/<run>/favourites answers what it answered before: the lines newest first, the folder of each,
    the user's folders and the session's token."""
    jobs, a = site["jobs"], site["people"]["a"]
    for run_id in (RUN_A, RUN_N, RUN_D):
        marked = jobs.favourites(a.user_id, run_id)
        assert a.get(f"/api/runs/{run_id}/favourites").json() == {
            "lines": [f["line"] for f in marked], "in": {f["line"]: f["folder_id"] for f in marked},
            "folders": jobs.folders(a.user_id), "token": a.headers["x-findaline-token"]}
    assert a.get(f"/api/runs/{RUN_X}/favourites").status_code == 404


# --- At most FAVOURITES_AT_ONCE lists built at once ---

class Blocked:
    """A build that waits on an event of its own: the calls started, the calls running, the most at once."""

    def __init__(self):
        self.lock = threading.Lock()
        self.started, self.running, self.most, self.gates, self.free = 0, 0, 0, [], False

    def __call__(self, result="built"):
        gate = threading.Event()
        if self.free:
            gate.set()
        with self.lock:
            self.started += 1
            self.running += 1
            self.most = max(self.most, self.running)
            self.gates.append(gate)
        try:
            if not gate.wait(30):
                raise TimeoutError("the test never opened the gate")
            if result == "error":
                raise RuntimeError("a build that fails")
            return result
        finally:
            with self.lock:
                self.running -= 1

    def open(self, index: int):
        self.gates[index].set()

    def open_all(self):
        """Every gate open, and the later builds not held (a failing test leaves no thread waiting)."""
        self.free = True
        for gate in self.gates:
            gate.set()


def until(condition, seconds: float = 10.0):
    """Wait (polling) until `condition()` holds; fail after `seconds`."""
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "the state was not reached"
        time.sleep(0.005)


async def until_async(condition, seconds: float = 10.0):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "the state was not reached"
        await asyncio.sleep(0.005)


class Client:
    """A request's client for the slots: it goes away when `leave()` is called."""

    def __init__(self):
        self.gone = asyncio.Event()

    async def receive(self):
        await self.gone.wait()
        return {"type": "http.disconnect"}

    def leave(self):
        self.gone.set()


LONG = 600.0  # the deadline of the slots in a test where no request may time out, however slow the PC is


class MovedClock:
    """An event loop's clock that the test moves on: the real monotonic time plus `ahead` seconds (its timers, a
    request's deadline too, come due when `ahead` passes them, whatever the real time)."""

    def __init__(self):
        self.ahead = 0.0

    def loop(self):
        loop = asyncio.new_event_loop()
        real = loop.time
        loop.time = lambda: real() + self.ahead
        return loop


def run_slots_test(main, clock=None):
    """asyncio.run(main(build)) with a fresh build (on the loop of `clock`, if given); every gate opened when main
    ends, also on a failure, so no thread of the pool stays waiting (and the loop's end never waits for one)."""
    build = Blocked()

    async def guarded():
        try:
            await main(build)
        finally:
            build.open_all()
    try:
        asyncio.run(guarded(), loop_factory=clock.loop if clock else None)
    finally:
        build.open_all()


def test_slots_bound_the_builds():
    """At most FAVOURITES_AT_ONCE (2) builds run at once; a third waits holding no thread of the pool and is
    built when a slot frees."""
    import anyio
    assert web.FAVOURITES_AT_ONCE == 2 and web.FAVOURITES_WAIT == 10
    assert web.FavouriteListSlots().wait == web.FAVOURITES_WAIT

    async def main(build):
        slots = web.FavouriteListSlots(wait=LONG)
        tasks = [asyncio.ensure_future(slots.run(Client(), build)) for _ in range(3)]
        await until_async(lambda: build.started == 2 and slots.waiting == 1)
        assert slots.running == 2
        assert anyio.to_thread.current_default_thread_limiter().borrowed_tokens == 2  # the waiting one holds none
        build.open(0)
        await until_async(lambda: build.started == 3)
        assert slots.running == 2 and slots.waiting == 0
        build.open(1)
        build.open(2)
        assert await asyncio.wait_for(asyncio.gather(*tasks), 30) == ["built"] * 3
        assert build.most == 2 and slots.running == 0
    run_slots_test(main)


def test_slots_answer_503_after_the_deadline():
    """A request that waited the deadline is answered 503 with Retry-After and the code favourites_busy; nothing
    of it is built."""
    from fastapi import HTTPException

    async def main(build):
        slots = web.FavouriteListSlots(wait=0.05)
        held = [asyncio.ensure_future(slots.run(Client(), build)) for _ in range(2)]
        await until_async(lambda: build.started == 2)
        with pytest.raises(HTTPException) as refused:
            await asyncio.wait_for(slots.run(Client(), build), 30)
        assert refused.value.status_code == 503 and refused.value.headers == {"Retry-After": str(web.FAVOURITES_RETRY)}
        assert refused.value.detail["code"] == "favourites_busy"
        assert refused.value.detail["message"] == messages.text("error.favourites_busy")
        assert build.started == 2 and slots.waiting == 0
        build.open(0)
        build.open(1)
        await asyncio.wait_for(asyncio.gather(*held), 30)
        assert slots.running == 0
    run_slots_test(main)


def test_slots_held_until_the_build_ends():
    """A slot stays taken until its build has ended, also when its request was given up meanwhile; a waiting
    request that is given up or whose client goes away takes no slot; a build that fails frees its slot. After all
    of it two build at once again and a third waits."""
    from fastapi import HTTPException

    async def main(build):
        slots = web.FavouriteListSlots(wait=LONG)
        first = asyncio.ensure_future(slots.run(Client(), build))
        second = asyncio.ensure_future(slots.run(Client(), lambda: build("error")))
        await until_async(lambda: build.started == 2)
        waiting = asyncio.ensure_future(slots.run(Client(), build))
        leaving = Client()
        gone = asyncio.ensure_future(slots.run(leaving, build))
        await until_async(lambda: slots.waiting == 2)
        waiting.cancel()  # given up while it waits
        leaving.leave()  # its client went away while it waits
        with pytest.raises(HTTPException) as refused:
            await asyncio.wait_for(gone, 30)
        assert refused.value.status_code == 503
        await until_async(lambda: slots.waiting == 0)
        assert waiting.cancelled() and slots.running == 2 and build.started == 2
        first.cancel()  # given up while it builds: the thread goes on, the slot stays taken
        await until_async(lambda: first.done())
        assert slots.running == 2 and build.running == 2
        build.open(0)
        await until_async(lambda: slots.running == 1)
        build.open(1)  # the build that fails
        with pytest.raises(RuntimeError):
            await asyncio.wait_for(second, 30)
        assert slots.running == 0 and slots.waiting == 0
        again = [asyncio.ensure_future(slots.run(Client(), build)) for _ in range(3)]
        await until_async(lambda: build.started == 4 and slots.waiting == 1)
        assert slots.running == 2
        for i in (2, 3, 4):
            await until_async(lambda: len(build.gates) > i)
            build.open(i)
        assert await asyncio.wait_for(asyncio.gather(*again), 30) == ["built"] * 3
        assert build.most == 2 and slots.running == 0
    run_slots_test(main)


def test_slot_handed_to_a_request_gone_goes_to_the_next(monkeypatch):
    """A slot handed to a waiting request whose client has gone by then is passed on to the next waiting request,
    which builds; the one gone is answered 503 and builds nothing. The hand-over's wake-up is held back (`_wake`
    recorded, not run), so the departure is seen first whatever the event loop's order."""
    from fastapi import HTTPException
    held_back = []
    real_wake = web._wake
    monkeypatch.setattr(web, "_wake", held_back.append)

    async def main(build):
        slots = web.FavouriteListSlots(wait=LONG)
        running = [asyncio.ensure_future(slots.run(Client(), build)) for _ in range(2)]
        await until_async(lambda: build.started == 2)
        leaving = Client()
        first = asyncio.ensure_future(slots.run(leaving, build))
        await until_async(lambda: slots.waiting == 1)
        second = asyncio.ensure_future(slots.run(Client(), build))
        await until_async(lambda: slots.waiting == 2)
        leaving.leave()
        build.open(0)  # its thread hands the slot to the first waiting request
        until(lambda: slots.waiting == 1)  # the loop held meanwhile: the departure is seen only after the hand-over
        with pytest.raises(HTTPException) as refused:
            await asyncio.wait_for(first, 30)
        assert refused.value.status_code == 503 and slots.waiting == 0
        await until_async(lambda: len(held_back) == 2 and slots.waiting == 0)  # passed on to the second
        assert slots.running == 2 and build.started == 2
        real_wake(held_back[1])
        await until_async(lambda: build.started == 3)
        build.open(1)
        build.open(2)
        assert await asyncio.wait_for(asyncio.gather(second, *running), 30) == ["built"] * 3
        assert slots.running == 0 and build.most == 2
    run_slots_test(main)


def test_slot_handed_over_at_the_deadline_is_taken(monkeypatch):
    """A slot handed over when the request's deadline has passed too is taken: the request builds, no 503. The
    hand-over's wake-up is held back (`_wake` recorded, not run); while the loop is held, the hand-over is done and
    the loop's clock is moved past the deadline, so the deadline is seen first. The deadline is long in real time:
    a slow PC cannot make it pass before the hand-over."""
    held_back = []
    monkeypatch.setattr(web, "_wake", held_back.append)
    clock = MovedClock()

    async def main(build):
        slots = web.FavouriteListSlots(wait=LONG)
        running = [asyncio.ensure_future(slots.run(Client(), build)) for _ in range(2)]
        await until_async(lambda: build.started == 2)
        late = asyncio.ensure_future(slots.run(Client(), build))
        await until_async(lambda: slots.waiting == 1)
        build.open(0)
        until(lambda: slots.waiting == 0)  # the loop held: the hand-over is done in the thread
        clock.ahead = 2 * LONG  # and, the loop still held, its deadline passed
        await until_async(lambda: build.started == 3)
        build.open(1)
        build.open(2)
        assert await asyncio.wait_for(asyncio.gather(late, *running), 30) == ["built"] * 3
        assert slots.running == 0 and slots.waiting == 0
    run_slots_test(main, clock)


def test_both_lists_share_the_bound(site):
    """The two routes share the bound of the process: with two lists of all favourites being built, a run's list
    that waits past the deadline is answered 503 (Retry-After, code favourites_busy); a third list waits and is
    built when one ends."""
    build = Blocked()
    real = rn.list_runs

    def list_runs(*args, **kwargs):
        build()
        return real(*args, **kwargs)
    slots = site["app"].state.favourite_lists
    a, b = _signed(site["people"]["a"]), _signed(site["people"]["b"])
    answers = []

    def ask(headers):
        answers.append(client.get("/api/favourites", headers=headers))
    with pytest.MonkeyPatch.context() as patch, TestClient(site["app"], base_url=URL) as client:
        patch.setattr(rn, "list_runs", list_runs)
        threads = [threading.Thread(target=ask, args=(h,), daemon=True) for h in (a, b)]
        try:
            slots.wait = 0.2  # set while nothing waits
            for thread in threads:
                thread.start()
            until(lambda: build.started == 2)
            refused = client.get(f"/api/runs/{RUN_A}/favourites", headers=a)
            assert refused.status_code == 503 and refused.headers["retry-after"] == str(web.FAVOURITES_RETRY)
            assert refused.json()["detail"]["code"] == "favourites_busy"
            assert slots.waiting == 0
            slots.wait = LONG  # set while nothing waits: the third request must be served, however slow the PC
            third = threading.Thread(target=ask, args=(a,), daemon=True)
            threads.append(third)
            third.start()
            until(lambda: slots.waiting == 1)
            assert build.started == 2
            build.open(0)
            until(lambda: build.started == 3)
            build.open(1)
            build.open(2)
        finally:  # no request left in flight when the client closes, also when an assert above failed
            build.open_all()
            for thread in threads:
                if thread.is_alive():
                    thread.join(30)
        assert sorted(r.status_code for r in answers) == [200, 200, 200] and build.most == 2
        assert client.get(f"/api/runs/{RUN_A}/favourites", headers=a).status_code == 200


def test_the_run_route_names_its_access_rule(site):
    """GET /api/runs/<run>/favourites depends on run_access itself (the access-rule test of tests/test_public.py
    reads the route's dependencies), after the rate's dependency: the rate is checked first."""
    from fastapi.routing import APIRoute
    route = next(r for r in site["app"].routes if isinstance(r, APIRoute) and r.path == "/api/runs/{run}/favourites"
                 and "GET" in r.methods)
    names = [getattr(d.call, "__name__", "") for d in route.dependant.dependencies]
    assert "run_access" in names and "favourites_user" in names
    assert names.index("favourites_user") < names.index("run_access")


def test_quick_lane_reader_closed_when_the_lane_ends(tmp_path, monkeypatch):
    """The quick lane's process (jobs.run_quick) closes every connection it opened, its idle reader too, when it
    ends (its worker gone)."""
    import progress
    import servicecounts
    import sources.choose
    monkeypatch.setattr(progress, "utf8_output", lambda: None)
    monkeypatch.setattr(servicecounts, "enable", lambda *args, **kwargs: None)
    for name in ("SLOT_MEMORY", "PUBLIC_TEXTS", "LANE_LIMITS"):
        monkeypatch.setattr(jb, name, getattr(jb, name))
    monkeypatch.setattr(sources.choose, "PUBLIC_SITE", sources.choose.PUBLIC_SITE)
    import psutil
    gone = next(pid for pid in range(4_000_000, 4_100_000, 4) if not psutil.pid_exists(pid))
    with counted_connections(monkeypatch) as opened:
        jb.run_quick(str(tmp_path), "w1", gone)  # its parent gone: it returns at its first look (after 2 s)
    assert opened.of("jobs.sqlite") >= 2
    left = [i for i, db in enumerate(opened) if not is_closed(db)]
    assert not left, f"{len(left)} of {len(opened)} connections left open"


# --- The rate of the two lists ---

def test_favourites_rate(site, monkeypatch):
    """The two lists share one rate of a limited user (Limits.favourites_rate, the public default 60 a minute and 600
    an hour): the 61st request in a minute is a 429 with Retry-After and the code rate_favourites, refused before
    anything of the list is read, and in the audit log as the other rates are; each user counts alone, an
    administrator not at all."""
    from settings import Limits
    _hold_rate_clock(monkeypatch)
    assert Limits.load(public=True).favourites_rate == "60/minute;600/hour"
    assert web.RATE_NAMES["favourites"] == "requests for favourites"
    a, b, admin = site["people"]["a"], site["people"]["b"], site["people"]["admin"]
    assert [a.get("/api/favourites").status_code for _ in range(30)] == [200] * 30
    assert [a.get(f"/api/runs/{RUN_A}/favourites").status_code for _ in range(30)] == [200] * 30
    with counted_connections(monkeypatch) as opened:  # also for a run the user may not open
        for path in ("/api/favourites", f"/api/runs/{RUN_A}/favourites", f"/api/runs/{RUN_X}/favourites"):
            refused = a.get(path)
            assert refused.status_code == 429 and int(refused.headers["retry-after"]) >= 1
            detail = refused.json()["detail"]
            assert detail["code"] == "rate_favourites" and detail["message"] == messages.text(
                "error.rate_favourites") == ("Too many requests for your favourites in a short time. Wait a minute "
                                             "and try again.")
    assert opened.of("jobs.sqlite") == 0  # nothing of a list read
    assert b.get("/api/favourites").status_code == 200  # b's own count
    assert [admin.get("/api/favourites").status_code for _ in range(70)] == [200] * 70
    rows = [e for e in audit.Audit(os.path.dirname(site["runs"])).entries(site["ids"]["a"]) if e["action"] == "refused"]
    assert [e["detail"] for e in rows] == [{"reason": "favourites rate", "status": 429}]


# --- The rate of changes: favourites, folders, rigs, share links, run names ---

def edit_routes(folder: int, rig: int) -> dict:
    """The eleven routes that change a user's favourites, folders, rigs, share links and run names: name -> (method,
    path, body), each a valid request of user a (on a's run RUN_A, a's folder `folder` and rig `rig`)."""
    from test_public import FAVOURITE
    line = key(0)
    return {"set_favourite": ("post", f"/api/runs/{RUN_A}/favourites", {"line": line, "favourite": True,
                                                                      "data": FAVOURITE}),
            "move_favourite": ("post", f"/api/runs/{RUN_A}/favourites/folder", {"line": line, "folder": None}),
            "add_folder": ("post", "/api/favourites/folders", {"name": "Sokoliki", "parent": None}),
            "change_folder": ("post", f"/api/favourites/folders/{folder}", {"name": "Tatry Zachodnie"}),
            "delete_folder": ("delete", f"/api/favourites/folders/{folder}", None),
            "add_rig": ("post", "/api/rigs", {"name": "long", "values": None}),
            "change_rig": ("post", f"/api/rigs/{rig}", {"name": "short"}),
            "delete_rig": ("delete", f"/api/rigs/{rig}", None),
            "share_run": ("post", f"/api/runs/{RUN_A}/share", None),
            "unshare_run": ("delete", f"/api/runs/{RUN_A}/share", None),
            "rename_run": ("post", f"/api/runs/{RUN_A}", {"name": "A's run, renamed"})}


def send(client, method: str, path: str, body=None):
    return getattr(client, method)(path, **({"json": body} if body is not None else {}))


def edit_site(tmp_path, settings, account_settings, providers, rate: str) -> dict:
    """A public app whose rate of changes is `rate`, with a's run RUN_A (a favourite of it), a folder and a rig of a."""
    from settings import Limits
    from test_public import RIG
    limits = Limits.load(public=True).model_copy(update={"edit_rate": rate})
    app = _public_app(tmp_path, settings, account_settings, providers, limits=limits)
    people = _clients(app, tmp_path, account_settings, ("a", "b", "unlimited", "admin"))
    ids = {who: client.user_id for who, client in people.items()}
    jobs = app.state.jobs
    add_runs(tmp_path, jobs, ids, [RUN_A])
    jobs.set_favourite(ids["a"], RUN_A, key(0), VALUES)
    folder = jobs.add_folder(ids["a"], "Tatry")
    rig = jobs.add_rig(ids["a"], "basic", RIG)
    return {"app": app, "people": people, "ids": ids, "jobs": jobs, "routes": edit_routes(folder, rig)}


EDIT_ROUTES = list(edit_routes(1, 1))


def test_edit_rate_default():
    """The public site's rate of changes: 120 a minute and 1,200 an hour, the kind `edit` ("changes")."""
    from settings import Limits
    assert Limits.load(public=True).edit_rate == "120/minute;1200/hour"
    assert web.RATE_NAMES["edit"] == "changes"
    assert messages.text("error.rate_edit") == "Too many changes in a short time. Wait a minute and try again."


@pytest.mark.parametrize("name", ["favourites_rate", "edit_rate", "estimate_rate"])
def test_rate_values_checked(name):
    """A rate's value is checked by Limits in the limits library's notation, the two new rates as the others: a
    value it cannot read is refused, a valid one kept."""
    from settings import Limits
    for bad in ("10/fortnight", "ten a minute", "10/minute;"):
        with pytest.raises(ValueError):
            Limits(**{name: bad})
    assert getattr(Limits(**{name: "3/minute;30/hour"}), name) == "3/minute;30/hour"


@pytest.mark.parametrize("name", EDIT_ROUTES)
def test_each_change_route_counts_against_the_edit_rate(name, tmp_path, settings, account_settings, providers,
                                                        monkeypatch):
    """Each of the eleven routes counts against the rate of changes: with a rate of 3 a minute the fourth request of
    a route is a 429 rate_edit, refused before anything of the route is read (no connection to jobs.sqlite, the run's
    access check included)."""
    _hold_rate_clock(monkeypatch)
    site = edit_site(tmp_path, settings, account_settings, providers, "3/minute")
    a = site["people"]["a"]
    method, path, body = site["routes"][name]
    assert [send(a, method, path, body).status_code != 429 for _ in range(3)] == [True] * 3
    with counted_connections(monkeypatch) as opened:
        refused = send(a, method, path, body)
    assert refused.status_code == 429 and refused.json()["detail"]["code"] == "rate_edit", refused.text
    assert int(refused.headers["retry-after"]) >= 1
    assert opened.of("jobs.sqlite") == 0


def test_the_change_routes_name_the_rate_first(site):
    """The rate's dependency (edit_user) is the first of each of the eleven routes, before run_access or own_run,
    which stay named on the route (the access-rule test of tests/test_public.py reads them there)."""
    from fastapi.routing import APIRoute
    endpoints = {r.endpoint.__name__: r for r in site["app"].routes if isinstance(r, APIRoute)}
    for name in EDIT_ROUTES:
        names = [getattr(d.call, "__name__", "") for d in endpoints[name].dependant.dependencies]
        assert names[0] == "edit_user", (name, names)
        rule = {"set_favourite": "run_access", "move_favourite": "run_access", "share_run": "own_run",
                "unshare_run": "own_run", "rename_run": "own_run"}.get(name)
        if rule:
            assert rule in names, (name, names)


def test_edit_rate_at_the_public_value(site, monkeypatch):
    """With the public site's rate, the 121st change in a minute is a 429 with Retry-After and the code rate_edit,
    and it writes nothing: no favourite, no audit row of a change; the refusal is one audit row as the other rates
    write it."""
    _hold_rate_clock(monkeypatch)
    a, jobs, ids = site["people"]["a"], site["jobs"], site["ids"]
    from test_public import FAVOURITE
    data_dir = os.path.dirname(site["runs"])
    for i in range(120):
        body = {"line": key(500 + i // 2), "favourite": i % 2 == 0, **({"data": FAVOURITE} if i % 2 == 0 else {})}
        assert a.post(f"/api/runs/{RUN_A}/favourites", json=body).status_code == 200
    before = jobs.favourites(ids["a"])
    changes = len([e for e in audit.Audit(data_dir).entries(ids["a"]) if e["action"] == "favourite"])
    refused = a.post(f"/api/runs/{RUN_A}/favourites", json={"line": key(700), "favourite": True, "data": FAVOURITE})
    assert refused.status_code == 429 and int(refused.headers["retry-after"]) >= 1
    detail = refused.json()["detail"]
    assert detail["code"] == "rate_edit" and detail["message"] == messages.text("error.rate_edit")
    assert jobs.favourites(ids["a"]) == before and key(700) not in {f["line"] for f in before}
    entries = audit.Audit(data_dir).entries(ids["a"])
    assert len([e for e in entries if e["action"] == "favourite"]) == changes == 120
    assert [e["detail"] for e in entries if e["action"] == "refused"] == [{"reason": "edit rate", "status": 429}]
    assert a.post("/api/favourites/folders", json={"name": "more"}).status_code == 429  # one budget


def test_edit_rate_one_budget_per_user(tmp_path, settings, account_settings, providers, monkeypatch):
    """The eleven routes share one budget of a user: two folders and a rig spend a rate of 3 a minute, then a change
    of the rig is refused; a request whose body is invalid is still a 429 (the rate first); another user counts
    alone; an administrator and a user whose limits are lifted are not counted."""
    _hold_rate_clock(monkeypatch)
    site = edit_site(tmp_path, settings, account_settings, providers, "3/minute")
    a, b = site["people"]["a"], site["people"]["b"]
    routes = site["routes"]
    assert send(a, *routes["add_folder"]).status_code == 200
    assert send(a, *routes["change_folder"]).status_code == 200
    assert send(a, *routes["change_rig"]).status_code == 200
    refused = send(a, *routes["change_rig"])
    assert refused.status_code == 429 and refused.json()["detail"]["code"] == "rate_edit"
    for method, path, body in (("post", "/api/favourites/folders", {"name": ""}), ("post", "/api/rigs", [1, 2]),
                               ("post", f"/api/runs/{RUN_A}/favourites", {"line": "nowhere"}),
                               ("post", f"/api/favourites/folders/{2 ** 40}", {})):
        assert send(a, method, path, body).status_code == 429, path
    assert send(b, *routes["add_folder"]).status_code == 200  # b's own count
    for who in ("admin", "unlimited"):
        assert [send(site["people"][who], "post", "/api/favourites/folders", {"name": f"f{i}"}).status_code
                for i in range(6)] == [200] * 6, who
    assert {e["detail"]["reason"] for e in audit.Audit(str(tmp_path)).entries(site["ids"]["a"])
            if e["action"] == "refused"} == {"edit rate"}


def test_edit_rate_not_counted_locally(tmp_path):
    """The local app counts no changes (no rate there)."""
    with TestClient(web.create_app(str(tmp_path), token="t", start_scheduler=False),
                    base_url="http://127.0.0.1:8765") as local:
        headers = {"x-findaline-token": "t"}
        assert [local.post("/api/favourites/folders", json={"name": f"f{i}"}, headers=headers).status_code
                for i in range(130)] == [200] * 130


# --- "Run again" against the rate of started searches; the estimate's rate before its request is read ---

def job_site(tmp_path, settings, account_settings, providers, monkeypatch, **limits_update) -> dict:
    """A public app with the site's limits changed by `limits_update` (the disk guard off, so that this PC's free
    space does not decide an answer) and the clients of a, b and an administrator; the rate's clock held."""
    from settings import Limits
    _hold_rate_clock(monkeypatch)
    limits = Limits.load(public=True).model_copy(update={"free_disk_gb_min": None, **limits_update})
    app = _public_app(tmp_path, settings, account_settings, providers, limits=limits)
    return {"app": app, "people": _clients(app, tmp_path, account_settings, ("a", "b", "admin")),
            "jobs": app.state.jobs}


def counted_validations(monkeypatch) -> list:
    """Every validation of a search request by the web (web.search_params) appends to the list returned."""
    validated = []
    real = web.search_params
    monkeypatch.setattr(web, "search_params", lambda request: validated.append(request) or real(request))
    return validated


def job_rows(jobs) -> int:
    return read(jobs.path, "SELECT COUNT(*) FROM jobs")[0]


def test_run_again_counts_against_the_job_rate(tmp_path, settings, account_settings, providers, monkeypatch):
    """Starting a search and "run again" share one budget, the rate of started searches (10 a minute): ten starts
    in a minute, mixed, then the eleventh of either kind is a 429 rate_job; a refused "run again" stores no job;
    another user counts alone."""
    from test_public import POINT
    site = job_site(tmp_path, settings, account_settings, providers, monkeypatch)
    a, b = site["people"]["a"], site["people"]["b"]
    first = a.post("/api/jobs", json={"params": POINT})
    assert first.status_code == 200, first.text
    done = first.json()["id"]
    assert a.delete(f"/api/jobs/{done}").status_code == 200  # finished: it may run again
    for i in range(9):  # nine more: "run again" and new searches in turn, each cancelled at once
        started = a.post(f"/api/jobs/{done}/again") if i % 2 == 0 else a.post("/api/jobs", json={"params": POINT})
        assert started.status_code == 200, (i, started.text)
        assert a.delete(f"/api/jobs/{started.json()['id']}").status_code == 200
    rows = job_rows(site["jobs"])
    for refused in (a.post(f"/api/jobs/{done}/again"), a.post("/api/jobs", json={"params": POINT})):
        assert refused.status_code == 429 and refused.json()["detail"]["code"] == "rate_job", refused.text
        assert int(refused.headers["retry-after"]) >= 1
    assert job_rows(site["jobs"]) == rows  # nothing stored
    assert b.post("/api/jobs", json={"params": POINT}).status_code == 200


def test_run_again_checks_the_quotas_before_the_request(tmp_path, settings, account_settings, providers,
                                                        monkeypatch):
    """With a quota spent, "run again" is refused by it before its stored request is validated, as a new search
    is; within the quota the stored request is validated once."""
    from test_public import POINT
    site = job_site(tmp_path, settings, account_settings, providers, monkeypatch, jobs_active_max=1)
    a = site["people"]["a"]
    done = a.post("/api/jobs", json={"params": POINT}).json()["id"]
    assert a.delete(f"/api/jobs/{done}").status_code == 200
    waiting = a.post("/api/jobs", json={"params": POINT}).json()["id"]  # the one search a may have waiting
    validated = counted_validations(monkeypatch)
    refused = a.post(f"/api/jobs/{done}/again")
    assert refused.status_code == 429 and refused.json()["detail"]["code"] == "quota_active", refused.text
    assert validated == []
    assert a.delete(f"/api/jobs/{waiting}").status_code == 200
    again = a.post(f"/api/jobs/{done}/again")
    assert again.status_code == 200 and len(validated) == 1


def test_estimate_rate_before_the_request(tmp_path, settings, account_settings, providers, monkeypatch):
    """The estimate's rate is checked before its request is validated: past the rate a request is refused without
    being validated, and a request that fails validation counts against the rate."""
    from test_public import POINT
    site = job_site(tmp_path, settings, account_settings, providers, monkeypatch, estimate_rate="2/minute")
    a, b = site["people"]["a"], site["people"]["b"]
    validated = counted_validations(monkeypatch)
    assert [a.post("/api/estimate", json={"params": POINT}).status_code for _ in range(2)] == [503, 503]  # no worker
    validated.clear()
    refused = [a.post("/api/estimate", json={"params": POINT}) for _ in range(3)]
    assert [r.status_code for r in refused] == [429] * 3 and validated == []
    assert refused[0].json()["detail"]["code"] == "rate_estimate"
    invalid = {"params": {**POINT, "max_length": 10 ** 6}}
    assert [b.post("/api/estimate", json=invalid).status_code for _ in range(2)] == [400, 400]
    assert b.post("/api/estimate", json={"params": POINT}).status_code == 429


# --- A block that lands while a search or a quick request is being stored ---

def block_before(site, method: str, who: str = "a"):
    """Wrap the queue's `method` (add, quick_add) so that its first call is preceded by the administrator blocking
    `who` through the administrator's route: the block lands after the request's sign-in check, before its insert."""
    jobs, admin, target = site["jobs"], site["people"]["admin"], site["people"][who]
    real = getattr(jobs, method)
    armed = [True]

    def wrapped(*args, **kwargs):
        if armed:
            armed.clear()
            answer = admin.post(f"/api/admin/users/{target.user_id}", json={"status": "blocked"})
            assert answer.status_code == 200, answer.text
        return real(*args, **kwargs)
    setattr(jobs, method, wrapped)


def opened_on(monkeypatch, call, name: str) -> int:
    """How many connections to the database file `name` a call opens."""
    with counted_connections(monkeypatch) as opened:
        call()
    return opened.of(name)


def test_search_stored_at_the_block_is_cancelled(tmp_path, settings, account_settings, providers, monkeypatch):
    """A search stored for a user who was blocked after the request's sign-in check is cancelled at once and never
    claimed; the request is refused as a blocked user's request is (403), and the cancelling is in the audit log."""
    from test_public import POINT
    site = job_site(tmp_path, settings, account_settings, providers, monkeypatch)
    a, jobs = site["people"]["a"], site["jobs"]
    block_before(site, "add")
    answer = a.post("/api/jobs", json={"params": POINT})
    assert answer.status_code == 403 and answer.json()["detail"] == "your account is not approved", answer.text
    [job] = jobs.all(a.user_id)
    assert job["status"] == "cancelled"
    assert jobs.claim("queued", "downloading", "w1") is None
    cancelled = [e for e in audit.Audit(str(tmp_path)).entries(a.user_id) if e["action"] == "job_cancel"]
    assert [(e["target"], e["detail"]) for e in cancelled] == [(job["id"], {"reason": "blocked"})]


def test_run_again_stored_at_the_block_is_cancelled(tmp_path, settings, account_settings, providers, monkeypatch):
    """The same for "run again"."""
    from test_public import POINT
    site = job_site(tmp_path, settings, account_settings, providers, monkeypatch)
    a, jobs = site["people"]["a"], site["jobs"]
    done = a.post("/api/jobs", json={"params": POINT}).json()["id"]
    assert a.delete(f"/api/jobs/{done}").status_code == 200
    block_before(site, "add")
    answer = a.post(f"/api/jobs/{done}/again")
    assert answer.status_code == 403, answer.text
    assert {j["status"] for j in jobs.all(a.user_id)} == {"cancelled"} and len(jobs.all(a.user_id)) == 2
    assert jobs.claim("queued", "downloading", "w1") is None


def test_search_cancelled_by_the_block_itself_is_recorded_once(tmp_path, settings, account_settings, providers,
                                                               monkeypatch):
    """A search stored before the administrator's route read the user's jobs is cancelled by that route (its
    user_status row lists it); the request's second look then cancels nothing and writes no job_cancel row of its own:
    one cancel recorded for the job, and the request is still refused (403)."""
    from test_public import POINT
    site = job_site(tmp_path, settings, account_settings, providers, monkeypatch)
    a, admin, jobs = site["people"]["a"], site["people"]["admin"], site["jobs"]
    real = jobs.add

    def add_then_block(*args, **kwargs):
        job_id = real(*args, **kwargs)
        assert admin.post(f"/api/admin/users/{a.user_id}", json={"status": "blocked"}).status_code == 200
        return job_id
    monkeypatch.setattr(jobs, "add", add_then_block)
    answer = a.post("/api/jobs", json={"params": POINT})
    assert answer.status_code == 403 and answer.json()["detail"] == "your account is not approved", answer.text
    [job] = jobs.all(a.user_id)
    assert job["status"] == "cancelled"
    entries = audit.Audit(str(tmp_path)).entries()
    assert [e["detail"]["cancelled"] for e in entries if e["action"] == "user_status"] == [[job["id"]]]
    assert [e for e in entries if e["action"] == "job_cancel"] == []


def test_run_again_names_the_rate_first(site):
    """"Run again" depends on the rate of started searches (starting_user) before own_job, which stays named on the
    route: the rate is counted before the job is read."""
    from fastapi.routing import APIRoute
    route = next(r for r in site["app"].routes if isinstance(r, APIRoute) and r.path == "/api/jobs/{job_id}/again")
    names = [getattr(d.call, "__name__", "") for d in route.dependant.dependencies]
    assert names[0] == "starting_user" and "own_job" in names, names


def test_quick_request_stored_at_the_block_is_removed(tmp_path, settings, account_settings, providers,
                                                      monkeypatch):
    """A quick request (an estimate) stored for a user who was blocked after the request's sign-in check is removed
    before the lane takes it and the request is refused (403), in the audit log."""
    from test_public import POINT
    site = job_site(tmp_path, settings, account_settings, providers, monkeypatch)
    a, jobs = site["people"]["a"], site["jobs"]
    monkeypatch.setattr(jobs, "worker_alive", lambda: True)
    monkeypatch.setattr(jobs, "quick_take", lambda task: {"code": 200, "body": {"answered": task}})  # no lane here
    block_before(site, "quick_add")
    answer = a.post("/api/estimate", json={"params": POINT})
    assert answer.status_code == 403 and answer.json()["detail"] == "your account is not approved", answer.text
    assert read(jobs.path, "SELECT COUNT(*) FROM quick")[0] == 0
    refused = [e for e in audit.Audit(str(tmp_path)).entries(a.user_id) if e["action"] == "refused"]
    assert [e["detail"] for e in refused] == [{"reason": "blocked", "status": 403}]


def test_not_blocked_user_reads_the_status_once_more(tmp_path, settings, account_settings, providers, monkeypatch):
    """A user who is not blocked gets what they got before (the search stored and waiting, the estimate's answer),
    with one more read of the accounts: one connection more than an administrator's request, whose status is not read
    again (an administrator cannot be blocked)."""
    from test_public import POINT
    site = job_site(tmp_path, settings, account_settings, providers, monkeypatch)
    a, admin, jobs = site["people"]["a"], site["people"]["admin"], site["jobs"]
    answers = {}

    def start(who):
        def call():
            answers[who] = site["people"][who].post("/api/jobs", json={"params": POINT})
        return call
    by_user = opened_on(monkeypatch, start("a"), "accounts.sqlite")
    by_admin = opened_on(monkeypatch, start("admin"), "accounts.sqlite")
    assert by_user == by_admin + 1
    assert answers["a"].status_code == 200 and jobs.get(answers["a"].json()["id"])["status"] == "queued"
    monkeypatch.setattr(jobs, "worker_alive", lambda: True)
    monkeypatch.setattr(jobs, "quick_take", lambda task: {"code": 200, "body": {"answered": True}})

    def estimate(who):
        def call():
            answers[who] = site["people"][who].post("/api/estimate", json={"params": POINT})
        return call
    by_user = opened_on(monkeypatch, estimate("a"), "accounts.sqlite")
    by_admin = opened_on(monkeypatch, estimate("admin"), "accounts.sqlite")
    assert by_user == by_admin + 1
    assert answers["a"].json() == answers["admin"].json() == {"answered": True}
    assert not [e for e in audit.Audit(str(tmp_path)).entries(a.user_id) if e["action"] in ("job_cancel", "refused")]
    assert admin.get("/api/jobs").status_code == 200


# --- The OSM regions' index: read by the web from the cache, fetched by the worker ---

def square(west, south, east, north) -> dict:
    return {"type": "Polygon", "coordinates": [[[west, south], [east, south], [east, north], [west, north],
                                                [west, south]]]}


GEOFABRIK = {"features": [  # a continent and two countries, as tests/test_osm.py's
    {"properties": {"id": "europe", "name": "Europe", "urls": {"pbf": "https://example.org/europe.osm.pbf"}},
     "geometry": square(0, 40, 30, 60)},
    {"properties": {"id": "island", "name": "Island", "parent": "europe",
                    "urls": {"pbf": "https://example.org/island.osm.pbf"}}, "geometry": square(10.05, 50.05, 10.2, 50.2)},
    {"properties": {"id": "mainland", "name": "Mainland", "parent": "europe",
                    "urls": {"pbf": "https://example.org/mainland.osm.pbf"}}, "geometry": square(10.3, 50.0, 12, 52)}]}
INDEX_JOB = {"osm": {"action": "index"}}


def no_network(monkeypatch) -> list:
    """Every request of osmextract's (servicecounts.get, requests.get) refused and noted in the list returned."""
    import osmextract
    asked = []

    def refuse(url, *args, **kwargs):
        asked.append(url)
        raise osmextract.requests.ConnectionError("no network in this test")
    monkeypatch.setattr(osmextract.servicecounts, "get", refuse)
    monkeypatch.setattr(osmextract.requests, "get", refuse)
    return asked


def index_jobs(jobs) -> list:
    """The OSM index jobs, oldest first."""
    db = sqlite3.connect(jobs.path)
    try:
        ids = [r[0] for r in db.execute("SELECT id, request FROM jobs ORDER BY created, rowid")
               if json.loads(r[1]) == INDEX_JOB]
    finally:
        db.close()
    return [jobs.get(i) for i in ids]


def run_osm_job(monkeypatch, data_dir, jobs, job_id):
    """The worker's phase of an OSM job (jobs.run_phase) in this process; what it changes here is put back."""
    import osm
    import progress
    import servicecounts
    import sources.choose
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(progress, "TEXT_INTERVAL", progress.TEXT_INTERVAL)
    monkeypatch.setattr(progress, "_listeners", list(progress._listeners))
    monkeypatch.setattr(progress, "utf8_output", lambda: None)
    monkeypatch.setattr(osm, "BEFORE_REQUEST", osm.BEFORE_REQUEST)
    monkeypatch.setattr(sources.choose, "PUBLIC_SITE", sources.choose.PUBLIC_SITE)
    assert jobs.claim("queued", "downloading", "w1")["id"] == job_id
    try:
        jb.run_phase(str(data_dir), job_id, "download", None, True)
    finally:
        servicecounts.disable()
    return jobs.get(job_id)


def test_osm_routes_without_the_index(tmp_path, settings, account_settings, providers, monkeypatch):
    """Without the cached index of Geofabrik's regions the OSM tab's two routes make no request: they answer 503
    osm_index_missing and queue one job that fetches it (not twice while one waits); an update needs no index."""
    import osmextract
    asked = no_network(monkeypatch)
    site = job_site(tmp_path, settings, account_settings, providers, monkeypatch)
    admin, jobs = site["people"]["admin"], site["jobs"]
    for answer in (admin.get("/api/osm?lat=50.1&lon=10.1"),
                   admin.post("/api/osm", json={"action": "download", "region": "island"}),
                   admin.get("/api/osm?lat=50.1&lon=10.1")):
        assert answer.status_code == 503, answer.text
        detail = answer.json()["detail"]
        assert detail["code"] == "osm_index_missing" and detail["message"] == messages.text("error.osm_index_missing")
    assert messages.text("error.osm_index_missing") == ("The list of Geofabrik regions is not fetched yet: it is in the "
                                                        "queue of the search service. Look again here when it is done.")
    assert asked == [] and not os.path.exists(tmp_path / "cache" / "osm" / "geofabrik-index.json")
    [job] = index_jobs(jobs)
    assert job["status"] == "queued" and job["user_id"] == admin.user_id
    assert admin.post("/api/osm", json={"action": "update", "region": "island"}).status_code == 400  # none downloaded
    assert osmextract.cached_index(str(tmp_path / "cache")) is None


def test_worker_fetches_the_index(tmp_path, settings, account_settings, providers, monkeypatch):
    """The index job the OSM tab queued is run by the worker, which writes the cached file; the routes then answer
    from it as before (the regions at a point, a continent refused early); a failed fetch fails the job and the next
    look queues another."""
    import osmextract
    site = job_site(tmp_path, settings, account_settings, providers, monkeypatch)
    admin, jobs = site["people"]["admin"], site["jobs"]
    asked = no_network(monkeypatch)
    assert admin.get("/api/osm?lat=50.1&lon=10.1").status_code == 503
    [job] = index_jobs(jobs)
    failed = run_osm_job(monkeypatch, tmp_path, jobs, job["id"])  # no network: the fetch fails
    assert failed["status"] == "failed" and asked == [osmextract.INDEX_URL]
    assert admin.get("/api/osm?lat=50.1&lon=10.1").status_code == 503
    second = [j for j in index_jobs(jobs) if j["status"] == "queued"]
    assert len(second) == 1

    class Answer:
        content = json.dumps(GEOFABRIK).encode()
        headers = {"Last-Modified": "Wed, 16 Dec 2026 00:00:00 GMT"}

        def raise_for_status(self):
            pass
    monkeypatch.setattr(osmextract.servicecounts, "get", lambda url, **kwargs: asked.append(url) or Answer())
    assert run_osm_job(monkeypatch, tmp_path, jobs, second[0]["id"])["status"] == "done"
    assert os.path.isfile(tmp_path / "cache" / "osm" / "geofabrik-index.json")
    asked.clear()
    regions = admin.get("/api/osm?lat=50.1&lon=10.1")
    assert regions.status_code == 200 and regions.json() == {
        "regions": [{"id": "island", "name": "Island", "depth": 1, "downloaded": False}], "extracts": []}
    continent = admin.post("/api/osm", json={"action": "download", "region": "europe"})
    assert continent.status_code == 400 and "continent" in continent.text
    assert admin.post("/api/osm", json={"action": "download", "region": "island"}).status_code == 200
    assert asked == [] and len(index_jobs(jobs)) == 2


def test_worker_refuses_a_continent(tmp_path, monkeypatch):
    """A download of a whole continent queued by any path is refused by the worker before anything is
    downloaded; a country is downloaded."""
    import osmextract
    (tmp_path / "cache" / "osm").mkdir(parents=True)
    (tmp_path / "cache" / "osm" / "geofabrik-index.json").write_text(json.dumps(GEOFABRIK))
    no_network(monkeypatch)
    downloads = []
    monkeypatch.setattr(osmextract, "download", lambda cache_dir, region: downloads.append(region))
    jobs = jb.Jobs(str(tmp_path), public=True)
    continent = jobs.add({"osm": {"action": "download", "region": "europe"}}, "OSM download: europe", 1)
    row = run_osm_job(monkeypatch, tmp_path, jobs, continent)
    assert row["status"] == "failed" and "continent" in row["error"] and downloads == []
    country = jobs.add({"osm": {"action": "download", "region": "island"}}, "OSM download: island", 1)
    assert run_osm_job(monkeypatch, tmp_path, jobs, country)["status"] == "done" and downloads == ["island"]
