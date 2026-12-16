"""Database connections of the queue, the accounts and the audit log (jobs.py, accounts.py, audit.py): each use
opens one and closes it; the favourites lists (GET /api/favourites, GET /api/runs/<run>/favourites): their answers,
how many of them are built at once and the rate of the two requests."""

import ast
import contextlib
import os
import sqlite3
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import accounts as ac  # noqa: E402
import audit  # noqa: E402
import jobs as jb  # noqa: E402
from settings import AccountSettings  # noqa: E402

pytest.importorskip("httpx2")
from test_public import ACCOUNTS  # noqa: E402

MODULES = ("jobs.py", "accounts.py", "audit.py")


@pytest.fixture
def account_settings(monkeypatch):
    for key, value in ACCOUNTS.items():
        monkeypatch.setenv(key, value)
    return AccountSettings.load()


@contextlib.contextmanager
def counted_connections(monkeypatch):
    """Every connection sqlite3.connect opens while the block runs, in a list (wrapped as a verifier would: the
    module's own connect, so jobs, accounts and audit open theirs through it)."""
    opened = []
    real = sqlite3.connect

    def connect(*args, **kwargs):
        db = real(*args, **kwargs)
        opened.append(db)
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
