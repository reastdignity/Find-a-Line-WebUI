"""tools/review_units.py `changed`, `places --since` and the catch-up's packet and account (tools/review_changed.py)
on a made-up history: a changed function, a moved function with the same body, a changed nested function, a new
file, a commit not picked, and the share of a unit's lines that are late."""

import json

import pytest

from test_review_units_tree import BETA, commit, make_repo, run

import review_changed as rch

SAVE = BETA.split("def save", 1)[1].split("\n\n\ndef load", 1)[0]
GAMMA = "\n\ndef save" + SAVE + "\n"
DELTA = "def fresh(x):\n    return x * 3\n"

SWEEPS = """### SW2: state files written in place
- **Runs:** 1.

### SW6: error paths
- **Runs:** 1.

### FL12: layout
- **Runs:** 1.
"""


def _history(tmp_path):
    """C: the made-up tree. P1 (picked): outer's nested inner changed, save moved to core/gamma.py as it was, a new
    file core/delta.py. P2 (not picked): load changed."""
    repo, map_path, start = make_repo(tmp_path)
    alpha = (repo / "core" / "alpha.py").read_text(encoding="utf-8")
    beta = (repo / "core" / "beta.py").read_text(encoding="utf-8")
    moved = beta.replace("def save" + SAVE + "\n\n\n", "")
    assert "def save" not in moved
    p1 = commit(repo, {"core/alpha.py": alpha.replace("return y + 1", "return y + 2"), "core/beta.py": moved,
                       "core/gamma.py": GAMMA, "core/delta.py": DELTA}, "P1", date="2026-01-02T12:00:00")
    p2 = commit(repo, {"core/beta.py": moved.replace("return None", "return {}")}, "P2", date="2026-01-03T12:00:00")
    sweeps = tmp_path / "sweeps.md"
    sweeps.write_text(SWEEPS, encoding="utf-8")
    return repo, map_path, start, p1, p2, str(sweeps)


def test_changed_lists_the_commits_and_their_blocks(tmp_path, capsys):
    repo, map_path, start, p1, p2, sweeps = _history(tmp_path)
    code, text, _ = run(capsys, "changed", "--since", start, "--repo", repo, "--map", map_path, "--sweeps", sweeps)
    assert code == 0, text
    assert f"| {p1[:10]} | P1 |" in text and f"| {p2[:10]} | P2 |" in text
    code, text, _ = run(capsys, "changed", "--since", start, "--repo", repo, "--map", map_path, "--sweeps", sweeps,
                        "--without", p2)
    assert f"| {p2[:10]} | P2 |" not in text and "1 commits" in text and "without 1 named" in text


def test_the_pick_gives_late_functions_by_their_own_lines(tmp_path, capsys):
    repo, map_path, start, p1, p2, sweeps = _history(tmp_path)
    out = tmp_path / "late"
    code, text, _ = run(capsys, "changed", "--since", start, "--picked", p1, "--repo", repo, "--map", map_path,
                        "--sweeps", sweeps, "--out", out)
    assert code == 0, text
    data = json.loads((out / "changed.json").read_text(encoding="utf-8"))
    u1 = next(u for u in data["units"] if u["id"] == "U1")
    late = {(x["file"], x["name"]): x for x in u1["late"]}
    changed = {(x["file"], x["name"]) for x in u1["changed"]}
    # the nested function alone is late, not the function around it
    assert ("core/alpha.py", "outer.inner") in late and ("core/alpha.py", "outer") not in changed
    # a function moved to a new file with its body as it was is no change
    assert ("core/gamma.py", "save") not in changed
    # a new file's function is late; a function changed by a commit not picked is changed, not late
    assert late[("core/delta.py", "fresh")]["how"] == "new"
    assert ("core/beta.py", "load") in changed and ("core/beta.py", "load") not in late
    # the share: lines the picked commit added or changed (blame) over the unit's lines
    lines = sum(len((repo / "core" / n).read_text(encoding="utf-8").splitlines())
                for n in ("alpha.py", "beta.py", "gamma.py", "delta.py"))
    assert u1["lines"] == lines and u1["late_lines"] == 1 + 2
    assert u1["share"] == round(3 / lines, 3)
    assert u1["first_read"] and u1["whole"]  # no ledger: never read, so read whole
    assert "NOTE no ledger (--private): no unit or half counts as read" in text
    assert data["cost"]["reads"] == [] and data["cost"]["runs"] >= 3  # U1 was never read: it waits in its tier


def test_a_whole_unit_above_the_share(tmp_path, capsys):
    repo, map_path, start, p1, p2, sweeps = _history(tmp_path)
    out = tmp_path / "late"
    code, text, _ = run(capsys, "changed", "--since", start, "--picked", f"{p1},{p2}", "--repo", repo, "--map",
                        map_path, "--sweeps", sweeps, "--out", out, "--whole-share", "0.01")
    assert code == 0, text
    u1 = next(u for u in json.loads((out / "changed.json").read_text())["units"] if u["id"] == "U1")
    assert u1["whole"] and ("core/beta.py", "load") in {(x["file"], x["name"]) for x in u1["late"]}


def test_changed_is_judged_against_the_ledgers_read(tmp_path, capsys):
    repo, map_path, start, p1, p2, sweeps = _history(tmp_path)
    private = tmp_path / "private"
    run(capsys, "ledger", "--private", private, "--id", "U1", "--kind", "unit read", "--stage", "2", "--state",
        "read in full", "--commit", p1)
    code, text, _ = run(capsys, "changed", "--since", start, "--picked", p1, "--repo", repo, "--map", map_path,
                        "--sweeps", sweeps, "--private", private, "--out", private / "late")
    assert code == 0, text
    data = json.loads((private / "late" / "changed.json").read_text(encoding="utf-8"))
    u1 = next(u for u in data["units"] if u["id"] == "U1")
    assert u1["base"] == p1 and u1["read_before"]
    assert {x["name"] for x in u1["changed"]} == {"load"} and u1["late"] == []  # read at P1: only P2 changed it


def test_late_places_of_a_sweep(tmp_path, capsys):
    repo, map_path, start, p1, p2, sweeps = _history(tmp_path)
    code, text, _ = run(capsys, "places", "SW6", "--since", start, "--picked", p2, "--repo", repo, "--map", map_path,
                        "--sweeps", sweeps)
    assert code == 0, text
    assert "| core/beta.py | load |" in text and "Late places only" in text
    code, text, _ = run(capsys, "places", "SW6", "--since", start, "--picked", p1, "--repo", repo, "--map", map_path,
                        "--sweeps", sweeps)
    assert code == 0 and "0 places" in text


def test_the_catch_up_packet_and_account(tmp_path, capsys):
    repo, map_path, start, p1, p2, sweeps = _history(tmp_path)
    private = tmp_path / "private"
    run(capsys, "ledger", "--private", private, "--id", "U1", "--kind", "unit read", "--stage", "2", "--state",
        "read in full", "--commit", start)  # read before: its late code only
    code, text, _ = run(capsys, "changed", "--since", start, "--picked", p1, "--repo", repo, "--map", map_path,
                        "--sweeps", sweeps, "--private", private, "--out", private / "late")
    assert code == 0, text
    code, text, _ = run(capsys, "packet", "late-U1", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 0, text
    late_md = (private / "packets" / "late-U1" / "late.md").read_text(encoding="utf-8")
    assert "outer.inner" in late_md and "fresh" in late_md and "(no card:" in late_md
    data = json.loads((private / "late" / "changed.json").read_text(encoding="utf-8"))
    late = next(u for u in data["units"] if u["id"] == "U1")["late"]
    assert sorted(x["name"] for x in late) == ["fresh", "outer.inner"]
    findings = tmp_path / "findings.json"
    findings.write_text("[]", encoding="utf-8")
    account = tmp_path / "account.md"
    late_json = private / "late" / "changed.json"
    account.write_text("core/alpha.py: 1 of 1\ncore/delta.py: 1 of 1\n"
                       "END unit=late-U1 files=2 functions=2/2 findings=0 claims=0\n", encoding="utf-8")
    code, text, _ = run(capsys, "validate", findings, "--account", account, "--late", late_json, "--repo", repo,
                        "--map", map_path, "--commit", p2)
    assert code == 0, text
    account.write_text("core/alpha.py: 1 of 2\ncore/delta.py: 1 of 1\n"
                       "END unit=late-U1 files=2 functions=2/3 findings=0 claims=0\n", encoding="utf-8")
    code, text, _ = run(capsys, "validate", findings, "--account", account, "--late", late_json, "--repo", repo,
                        "--map", map_path, "--commit", p2)
    assert code == 1 and "counts 3 late functions and blocks, `changed --picked` lists 2" in text


def _account_from_job(job, uid):
    """An account built from the numbers a packet's job.md gives, as a reader copies them."""
    import re
    rows = [(p, int(n)) for p, n in re.findall(r"^- (\S+): lines \d+-\d+; (?:late functions and blocks|entries to "
                                               r"count): (\d+)$", job, re.M)]
    n_files = int(re.search(r"\(your closing line's files=(\d+)\)", job).group(1))
    total = int(re.search(r"functions=<read>/(\d+)", job).group(1))
    return "".join(f"{p}: {n} of {n}\n" for p, n in rows if n) + \
        f"END unit={uid} files={n_files} functions={total}/{total} findings=0 claims=0\n"


def test_a_late_reads_packet_gives_the_numbers_validate_takes(tmp_path, capsys):
    """job.md of a read of late code gives the files with late code and their late functions and blocks; read whole
    (never read before), the files with entries and their entries, classes too: an account that copies them
    passes `validate --late`."""
    for read_before, want in ((True, "functions=2/2"), (False, "functions=10/10")):
        (tmp_path / str(read_before)).mkdir()
        repo, map_path, start, p1, p2, sweeps = _history(tmp_path / str(read_before))
        private = tmp_path / str(read_before) / "private"
        if read_before:
            run(capsys, "ledger", "--private", private, "--id", "U1", "--kind", "unit read", "--stage", "2",
                "--state", "read in full", "--commit", start)
        code, text, _ = run(capsys, "changed", "--since", start, "--picked", p1, "--repo", repo, "--map", map_path,
                            "--sweeps", sweeps, "--private", private, "--out", private / "late")
        assert code == 0, text
        code, text, _ = run(capsys, "packet", "late-U1", "--private", private, "--repo", repo, "--map", map_path)
        assert code == 0, text
        job = (private / "packets" / "late-U1" / "job.md").read_text(encoding="utf-8")
        account = _account_from_job(job, "late-U1")
        assert want in account, (job, account)
        (tmp_path / "findings.json").write_text("[]", encoding="utf-8")
        (tmp_path / "account.md").write_text(account, encoding="utf-8")
        code, text, _ = run(capsys, "validate", tmp_path / "findings.json", "--account", tmp_path / "account.md",
                            "--late", private / "late" / "changed.json", "--repo", repo, "--map", map_path,
                            "--commit", p2)
        assert code == 0, (job, account, text)
        outline = (private / "packets" / "late-U1" / "outline.md").read_text(encoding="utf-8")
        assert ("Entries to count" in outline) == (not read_before)  # only where the unit is read whole


def test_a_copy_of_a_body_that_still_stands_is_new(tmp_path, capsys):
    repo, map_path, start = make_repo(tmp_path)
    beta = (repo / "core" / "beta.py").read_text(encoding="utf-8")
    copied = "\n\ndef save_again" + SAVE + "\n"
    p1 = commit(repo, {"core/beta.py": beta + copied}, "P1", date="2026-01-02T12:00:00")
    out = tmp_path / "late"
    code, text, _ = run(capsys, "changed", "--since", start, "--picked", p1, "--repo", repo, "--map", map_path,
                        "--out", out, "--sweeps", _sweeps(tmp_path))
    assert code == 0, text
    u1 = next(u for u in json.loads((out / "changed.json").read_text())["units"] if u["id"] == "U1")
    assert [(x["name"], x["how"]) for x in u1["late"]] == [("save_again", "new")]


def test_a_half_counts_its_own_late_code(tmp_path, capsys):
    repo, map_path, start = make_repo(tmp_path)
    app = (repo / "web" / "app.py").read_text(encoding="utf-8")
    p1 = commit(repo, {"web/app.py": app.replace("return 2", "return 3")}, "P1", date="2026-01-02T12:00:00")
    private = tmp_path / "private"
    for half in ("U2a", "U2b"):
        run(capsys, "ledger", "--private", private, "--id", half, "--kind", "unit read", "--stage", "2", "--state",
            "read in full", "--commit", start)
    code, text, _ = run(capsys, "changed", "--since", start, "--picked", p1, "--repo", repo, "--map", map_path,
                        "--private", private, "--out", private / "late", "--sweeps", _sweeps(tmp_path))
    assert code == 0, text
    units = {u["id"]: u for u in json.loads((private / "late" / "changed.json").read_text())["units"]}
    assert [x["name"] for x in units["U2b"]["late"]] == ["create_app.second"]
    assert "U2a" not in units  # no late or changed code in the first half
    assert units["U2b"]["late_lines"] == 1 and units["U2"]["late_lines"] == 1 and not units["U2b"]["whole"]
    findings = tmp_path / "findings.json"
    findings.write_text("[]", encoding="utf-8")
    account = tmp_path / "account.md"
    account.write_text("web/app.py: 1 of 1\nEND unit=late-U2b files=1 functions=1/1 findings=0 claims=0\n",
                       encoding="utf-8")
    code, text, _ = run(capsys, "validate", findings, "--account", account, "--late", private / "late" /
                        "changed.json", "--repo", repo, "--map", map_path, "--commit", p1)
    assert code == 0, text  # counted against U2b's own row, not the whole of U2


def test_a_rule_bullet_gets_an_area_and_stale_verdicts_leave_the_packet(tmp_path, capsys):
    repo, map_path, start, p1, p2, sweeps = _history(tmp_path)
    rule = (repo / ".claude" / "rules" / "core-rule.md").read_text(encoding="utf-8")
    p3 = commit(repo, {".claude/rules/core-rule.md": rule.replace(
        "## Pitfalls", "- A new pair that names no file.\n\n## Pitfalls")}, "P3", date="2026-01-04T12:00:00")
    with open(sweeps, "a", encoding="utf-8") as f:
        f.write("\n### SW1: a rule repeated\n- **Runs:** 1.\n")
    private = tmp_path / "private"
    (private / "verdicts").mkdir(parents=True)
    (private / "verdicts" / "SW6p1.json").write_text(json.dumps([
        {"file": "core/alpha.py", "function": "outer.inner", "line": 9, "sweep": "SW6", "verdict": "fine"},
        {"file": "core/alpha.py", "function": "Box.grow", "line": 19, "sweep": "SW6", "verdict": "fine"}]))
    code, text, _ = run(capsys, "changed", "--since", start, "--picked", f"{p1},{p3}", "--repo", repo, "--map",
                        map_path, "--sweeps", sweeps, "--out", private / "late")
    assert code == 0, text
    data = json.loads((private / "late" / "changed.json").read_text(encoding="utf-8"))
    bullet = next(p for p in data["places"]["SW1"] if "names no file" in p["what"])
    assert bullet["area"] == "core"  # from the rule's paths:, not a group outside the units
    code, text, _ = run(capsys, "packet", "late-U1", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 0, text
    verdicts = (private / "packets" / "late-U1" / "verdicts.md").read_text(encoding="utf-8")
    assert "Box.grow" in verdicts and "outer.inner" not in verdicts


def _sweeps(tmp_path):
    path = tmp_path / "sweeps.md"
    path.write_text(SWEEPS, encoding="utf-8")
    return str(path)


def _diff(tmp_path, before, after):
    """The changes between two commits of a made-up repository, by Differ, as {(file, block): how}. Differ can start
    Node for viewer files (TypeScript's outline): skipped without Node, as the suite's Node tests are
    (tests/test_node_gate.py), though these trees hold Python files only."""
    import shutil
    if shutil.which("node") is None:
        pytest.skip("needs Node: Differ can start it for the viewer's files")
    import review_common as rc
    tmp_path.mkdir(parents=True, exist_ok=True)
    repo, _, _ = make_repo(tmp_path)
    old = commit(repo, before, "before", date="2026-01-02T12:00:00")
    new = commit(repo, after, "after", date="2026-01-03T12:00:00")
    git = rc.Git(str(repo))
    paths = sorted(set(before) | set(after))
    changes, _ = rch.Differ(git).changes(old, new, paths, paths)
    return {(c.path, c.block.name): (c.how, len(c.changed_lines)) for c in changes}


def test_a_statement_that_changes_its_depth_is_a_change(tmp_path):
    old = "def total(xs, log):\n    s = 0\n    for x in xs:\n        s += x\n        log(s)\n    return s\n"
    new = "def total(xs, log):\n    s = 0\n    for x in xs:\n        s += x\n    log(s)\n    return s\n"
    assert _diff(tmp_path, {"core/m.py": old}, {"core/m.py": new}) == {("core/m.py", "total"): ("changed", 1)}


def test_a_function_moved_whole_to_another_depth_is_a_move(tmp_path):
    old = "def keep(a):\n    if a:\n        return a\n    return 0\n"
    new = "class Holder:\n    def keep(a):\n        if a:\n            return a\n        return 0\n"
    got = _diff(tmp_path, {"core/m.py": old}, {"core/m.py": new})
    assert ("core/m.py", "Holder.keep") not in got and got == {("core/m.py", "class Holder"): ("new", 1)}


def test_a_getter_and_its_setter_are_two_blocks(tmp_path):
    old = ("class Box:\n    @property\n    def size(self):\n        return self._s\n\n"
           "    @size.setter\n    def size(self, v):\n        self._s = v\n")
    new = old.replace("return self._s", "return self._s * 2")
    assert _diff(tmp_path, {"core/m.py": old}, {"core/m.py": new}) == {("core/m.py", "Box.size"): ("changed", 1)}
    changed_setter = old.replace("self._s = v", "self._s = -v")
    assert _diff(tmp_path / "b", {"core/m.py": old}, {"core/m.py": changed_setter}) == {
        ("core/m.py", "Box.size#2"): ("changed", 1)}


def test_a_move_with_changed_defaults_is_a_change(tmp_path):
    fetch = "def fetch(url, tries=3):\n    for _ in range(tries):\n        return url\n"
    got = _diff(tmp_path, {"core/net1.py": fetch, "core/net2.py": "X = 1\n"},
                {"core/net1.py": None, "core/net2.py": "X = 1\n\n\n" + fetch.replace("tries=3", "tries=0")})
    assert got == {("core/net2.py", "fetch"): ("changed", 1)}  # compared with what it was where it stood
    renamed = _diff(tmp_path / "b", {"core/net1.py": fetch, "core/net2.py": "X = 1\n"},
                    {"core/net1.py": None, "core/net2.py": "X = 1\n\n\n" + fetch.replace("fetch", "get")})
    assert renamed == {}  # a rename with the body as it was


def test_a_new_function_is_new_beside_one_of_its_name_that_stands(tmp_path):
    old_class = "class Old:\n    def __init__(self):\n        self.a = 1\n"
    fresh = "class Fresh:\n    def __init__(self):\n        self.a = 1\n        self.b = 2\n        self.c = 3\n"
    got = _diff(tmp_path, {"core/old.py": old_class}, {"core/old.py": old_class, "core/fresh.py": fresh})
    assert got[("core/fresh.py", "Fresh.__init__")] == ("new", 4)


def test_a_sweep_is_judged_against_its_own_run(tmp_path, capsys):
    repo, map_path, start, p1, p2, sweeps = _history(tmp_path)
    private = tmp_path / "private"
    run(capsys, "ledger", "--private", private, "--id", "SW6p1", "--kind", "sweep", "--stage", "1", "--state",
        "returned", "--commit", start)
    run(capsys, "ledger", "--private", private, "--id", "U1", "--kind", "unit read", "--stage", "2", "--state",
        "read in full", "--commit", p2)  # the unit was read after P2 changed load; the sweep ran before
    code, text, _ = run(capsys, "places", "SW6", "--since", start, "--picked", p2, "--private", private, "--repo",
                        repo, "--map", map_path, "--sweeps", sweeps)
    assert code == 0 and "| core/beta.py | load |" in text, text
    (private / "verdicts").mkdir()
    (private / "verdicts" / "SW6p1.json").write_text(json.dumps([
        {"file": "core/beta.py", "function": "load", "line": 12, "sweep": "SW6p1", "verdict": "fine"}]))
    code, text, _ = run(capsys, "changed", "--since", start, "--picked", p2, "--private", private, "--repo", repo,
                        "--map", map_path, "--sweeps", sweeps, "--out", private / "late")
    assert code == 0, text
    assert "SW6" in json.loads((private / "late" / "changed.json").read_text())["places"]
    (private / "findings").mkdir()
    for name, what in (("U1.json", "a finding of U1"), ("U10.json", "a finding of another unit")):
        (private / "findings" / name).write_text(json.dumps([{"id": name[:-5] + "-1", "grade": "C", "what": what}]))
    code, text, _ = run(capsys, "packet", "late-U1", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 0, text
    assert "load" not in (private / "packets" / "late-U1" / "verdicts.md").read_text(encoding="utf-8")
    late_md = (private / "packets" / "late-U1" / "late.md").read_text(encoding="utf-8")
    assert "a finding of U1" in late_md and "another unit" not in late_md
    for pid in ("late-core", "late-SW6"):  # a run of an area's late places, and a sweep's own run
        code, text, _ = run(capsys, "packet", pid, "--private", private, "--repo", repo, "--map", map_path)
        assert code == 0, text
        places = (private / "packets" / pid / "places.md").read_text(encoding="utf-8")
        assert "| core/beta.py | load |" in places and "SW6" in places, pid


def test_own_commits_by_the_ledger_and_the_cost_of_read_and_new_units(tmp_path, capsys):
    from test_review_units_tree import unit_map
    m = unit_map()
    m["units"].append({"id": "U5", "name": "Extra", "area": "core", "read": "tier 3", "order": 4, "effort": "low",
                       "rules": [], "code_map": "core.md", "tests": [], "patterns": ["extra/**"]})
    repo, map_path, start = make_repo(tmp_path, the_map=m)
    alpha = (repo / "core" / "alpha.py").read_text(encoding="utf-8")
    p1 = commit(repo, {"core/alpha.py": alpha.replace("return y + 1", "return y + 5"),
                       "extra/new.py": "def made():\n    return 1\n"}, "P1", date="2026-01-02T12:00:00")
    without_use = BETA.split("\n\n\ndef use")[0] + "\n"
    p2 = commit(repo, {"core/beta.py": without_use}, "P2: a removal", date="2026-01-03T12:00:00")
    p3 = commit(repo, {"core/beta.py": without_use + "\n\ndef fixed():\n    return 0\n"}, "P3: a fix",
                date="2026-01-04T12:00:00")
    private = tmp_path / "private"
    for rid, kind, stage, sha in (("U1", "unit read", "2", start), ("removal-old", "fix task", "3", p2),
                                  ("fix-1", "fix task", "catch-up", p3)):
        run(capsys, "ledger", "--private", private, "--id", rid, "--kind", kind, "--stage", stage, "--state",
            "decided", "--commit", sha)
    code, text, _ = run(capsys, "changed", "--since", start, "--private", private, "--repo", repo, "--map",
                        map_path, "--sweeps", _sweeps(tmp_path))
    assert code == 0, text
    assert "| own: the ledger's removal-old |" in text and "P3: a fix" not in text
    code, text, _ = run(capsys, "changed", "--since", start, "--picked", p1, "--private", private, "--repo", repo,
                        "--map", map_path, "--sweeps", _sweeps(tmp_path), "--out", tmp_path / "late")
    assert code == 0, text
    data = json.loads((tmp_path / "late" / "changed.json").read_text(encoding="utf-8"))
    assert data["cost"]["reads"] == ["U1", "U5"]  # U1 was read and holds late code; U5 is a new unit
    assert next(u for u in data["units"] if u["id"] == "U5")["new_unit"]


def test_each_part_of_a_sweep_is_judged_against_its_own_run(tmp_path, capsys):
    repo, map_path, start, p1, p2, sweeps = _history(tmp_path)
    private = tmp_path / "private"
    (private / "places").mkdir(parents=True)
    (private / "places" / "SW6.json").write_text(json.dumps({"sweep": "SW6", "commit": start, "parts": [
        {"id": "SW6p1", "places": [{"file": "core/beta.py", "function": "load", "line": 14}]},
        {"id": "SW6p2", "places": []}]}), encoding="utf-8")
    for pid, sha in (("SW6p1", start), ("SW6p2", p2)):  # part 2 ran later, after P2 changed load
        run(capsys, "ledger", "--private", private, "--id", pid, "--kind", "sweep", "--stage", "1", "--state",
            "returned", "--commit", sha)
    code, text, _ = run(capsys, "places", "SW6", "--since", start, "--picked", p2, "--private", private, "--repo",
                        repo, "--map", map_path, "--sweeps", sweeps)
    assert code == 0 and "| core/beta.py | load |" in text, text  # judged against part 1's run, the start
    (private / "verdicts").mkdir()
    (private / "verdicts" / "SW6p1.json").write_text(json.dumps([
        {"file": "core/beta.py", "function": "load", "line": 14, "sweep": "SW6p1", "verdict": "fine"}]))
    code, text, _ = run(capsys, "changed", "--since", start, "--picked", p2, "--private", private, "--repo", repo,
                        "--map", map_path, "--sweeps", sweeps, "--out", private / "late")
    assert code == 0, text
    data = json.loads((private / "late" / "changed.json").read_text(encoding="utf-8"))
    assert [p["part"] for p in data["places"]["SW6"]] == ["SW6p1"] and data["sweep_base"]["SW6"] == start
    code, text, _ = run(capsys, "packet", "late-U1", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 0, text
    assert "load" not in (private / "packets" / "late-U1" / "verdicts.md").read_text(encoding="utf-8")


def _sw6(private, commit, parts):
    (private / "places").mkdir(parents=True, exist_ok=True)
    (private / "places" / "SW6.json").write_text(json.dumps({"sweep": "SW6", "commit": commit, "parts": [
        {"id": pid, "places": rows} for pid, rows in parts]}), encoding="utf-8")


def test_a_stored_list_the_runs_did_not_use_is_not_trusted(tmp_path, capsys):
    repo, map_path, start, p1, p2, sweeps = _history(tmp_path)
    load = [{"file": "core/beta.py", "function": "load", "line": 14}]
    private = tmp_path / "private"
    for pid, sha in (("SW6p1", start), ("SW6p2", p2)):
        run(capsys, "ledger", "--private", private, "--id", pid, "--kind", "sweep", "--stage", "1", "--state",
            "returned", "--commit", sha)
    _sw6(private, p1, [("SW6p1", []), ("SW6p2", load)])  # made at P1, which no run used
    code, text, _ = run(capsys, "places", "SW6", "--since", start, "--picked", p2, "--private", private, "--repo",
                        repo, "--map", map_path, "--sweeps", sweeps)
    assert code == 0 and "| core/beta.py | load |" in text, text  # the oldest run, not part 2's
    assert "is not the one the ledger's runs used" in text
    run(capsys, "ledger", "--private", private, "--id", "SW6p1", "--commit", p2)
    run(capsys, "ledger", "--private", private, "--id", "SW6p2", "--commit", start)
    _sw6(private, start, [("SW6p1", load), ("SW6p2", load)])  # the right list; load in both parts
    code, text, _ = run(capsys, "places", "SW6", "--since", start, "--picked", p2, "--private", private, "--repo",
                        repo, "--map", map_path, "--sweeps", sweeps)
    assert code == 0 and "| core/beta.py | load |" in text, text  # of two parts, the older run (part 2's)
    assert "is not the one" not in text


def test_a_half_never_read_is_read_whole(tmp_path, capsys):
    repo, map_path, start = make_repo(tmp_path)
    app = (repo / "web" / "app.py").read_text(encoding="utf-8")
    p1 = commit(repo, {"web/app.py": app.replace("return 2", "return 3")}, "P1", date="2026-01-02T12:00:00")
    private = tmp_path / "private"
    run(capsys, "ledger", "--private", private, "--id", "U2a", "--kind", "unit read", "--stage", "2", "--state",
        "read in full", "--commit", start)
    run(capsys, "ledger", "--private", private, "--id", "U2b", "--kind", "unit read", "--stage", "2", "--state",
        "cut", "--commit", start)  # cut is no read
    code, text, _ = run(capsys, "changed", "--since", start, "--picked", p1, "--repo", repo, "--map", map_path,
                        "--private", private, "--out", private / "late", "--sweeps", _sweeps(tmp_path))
    assert code == 0, text
    data = json.loads((private / "late" / "changed.json").read_text(encoding="utf-8"))
    u2b = next(u for u in data["units"] if u["id"] == "U2b")
    assert not u2b["read_before"] and u2b["first_read"] and u2b["whole"]
    assert "U2b" not in data["cost"]["reads"]  # a half that waited is counted in its tier already
    code, text, _ = run(capsys, "packet", "late-U2b", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 0, text
    assert "Not read before" in (private / "packets" / "late-U2b" / "late.md").read_text(encoding="utf-8")


def test_a_same_named_block_inserted_before_keeps_the_old_ones_partner(tmp_path):
    old = ("class Box:\n    @property\n    def size(self):\n        return self._s\n\n"
           "    @size.setter\n    def size(self, v):\n        self._s = v\n")
    new = old.replace("class Box:\n", "class Box:\n    def size(self):\n        return 0\n\n")
    assert _diff(tmp_path, {"core/m.py": old}, {"core/m.py": new}) == {("core/m.py", "Box.size"): ("new", 2)}


def test_blocks_and_moves():
    old = "def a():\n    return 1\n\n\ndef b():\n    x = 1\n    return x\n"
    new = "def renamed():\n    return 1\n\n\ndef b():\n    x = 2\n    return x\n"
    import review_common as rc
    ob = rch.blocks_of(old, rc.python_outline(old)[0])
    nb = rch.blocks_of(new, rc.python_outline(new)[0])
    moved = {b.body: "x.py" for b in ob.values() if b.kind == "function"}
    by_name = {}
    changes = rch.compare("x.py", old, new, ob, nb, moved, by_name)
    assert [(c.block.name, c.how, c.changed_lines) for c in changes] == [("b", "changed", [6])]
    lines = rch.line_blocks("a: 1\n\nb: 2\nc: 3\n\nd: 4\n", "a: 1\n\nb: 2\nc: 9\n\nd: 4\n")
    assert [(b.name, b.lines) for b in lines] == [("lines 3-4", [4])]


def test_a_run_judges_150_late_places_and_a_sweep_keeps_its_own_from_half(tmp_path, capsys):
    """Gate 1, item 39: the catch-up's late places a run default to 150, as the pilot measured, in `changed` and in
    `packet late-<area>`; a sweep keeps a run of its own from half of `--per-run`, whatever it is."""
    import review_units
    assert review_units.parser().parse_args(["changed", "--since", "x"]).per_run == rch.LATE_PER_RUN == 150
    row = {"file": "core/beta.py", "area": "core"}
    for n, per_run, own in ((74, 150, False), (75, 150, True), (75, 300, False), (150, 300, True)):
        cost = rch.cost([], {"SW6": [row] * n}, per_run, 0.33, lambda f: "core")
        assert (cost["sweeps_with_their_own_run"] == ["SW6"]) == own, (n, per_run)
        assert cost["runs_of_late_places"] == ({} if own else {"core": 1})
    repo, map_path, start = make_repo(tmp_path)
    private = tmp_path / "private"
    (private / "late").mkdir(parents=True)
    places = [{"file": "core/beta.py", "function": None, "line": i, "what": "made up"} for i in range(1, 161)]
    (private / "late" / "changed.json").write_text(json.dumps({
        "since": start, "picked": [start], "places": {"SW6": places},
        "cost": {"sweeps_with_their_own_run": []}}), encoding="utf-8")
    code, text, _ = run(capsys, "packet", "late-core-p2", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 0, text  # 160 late places: two runs of at most 150
    assert "(part 2 of 2)" in (private / "packets" / "late-core-p2" / "job.md").read_text(encoding="utf-8")
    code, _, err = run(capsys, "packet", "late-core-p3", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 2 and "has 2 runs of late places" in err
    code, text, _ = run(capsys, "packet", "late-core-p4", "--private", private, "--repo", repo, "--map", map_path,
                        "--per-run", "40")
    assert code == 0, text


CORE_DIGEST = "# Made-up digest of the area core\nK-core-1 [core] beta.load gives None on any error, decided\n" \
              "D-core-2 [core] alpha.outer is decided\n"
CORE_MORE = "D-core-3 [core] core/beta.py in the overflow\nD-core-4 [core] Box.grow in the overflow\n"
TOOLS_DIGEST = "D-tools-1 [tools] gadget.main is decided\nD-tools-2 [tools] another made-up tool, unrelated\n"
U1_LEADS = [{"file": "core/beta.py", "line": 6, "tool": "ruff", "rule": "C901", "text": "in save"},
            {"file": "core/beta.py", "line": 12, "tool": "ruff", "rule": "PLR0912", "text": "in load"},
            {"file": "core/beta.py", "line": 18, "tool": "jscpd", "rule": "", "text": "in use"},
            {"file": "core/alpha.py", "line": 9, "tool": "ruff", "rule": "F811", "text": "no place's file"}]


def _late_tree(tmp_path):
    """The made-up tree with a made-up pick: late places of SW6 (load) and of a tool server (FL2) grouped by area, SW2
    (save) in a run of its own; the areas' digests and the units' leads."""
    repo, map_path, start = make_repo(tmp_path)
    private = tmp_path / "private"
    for folder in ("late", "digest", "leads"):
        (private / folder).mkdir(parents=True)
    places = {"SW6": [{"file": "core/beta.py", "function": "load", "line": 14, "what": "made up", "area": "core"}],
              "FL2": [{"file": "tools/gadget.py", "function": None, "line": 1, "what": "made up", "area": "tools",
                       "kind": "tool_server"}],
              "SW2": [{"file": "core/beta.py", "function": "save", "line": 6, "what": "made up", "area": "core",
                       "kind": "write_open"}]}
    (private / "late" / "changed.json").write_text(json.dumps({
        "since": start, "picked": [start], "units": [], "places": places,
        "cost": {"sweeps_with_their_own_run": ["SW2"]}}), encoding="utf-8")
    for name, text in (("core.md", CORE_DIGEST), ("core-more.md", CORE_MORE), ("tools.md", TOOLS_DIGEST)):
        (private / "digest" / name).write_text(text, encoding="utf-8")
    (private / "leads" / "U1.json").write_text(json.dumps(U1_LEADS), encoding="utf-8")
    (private / "leads" / "U3.json").write_text(json.dumps([
        {"file": "tools/gadget.py", "line": 10, "tool": "ruff", "rule": "C901", "text": "below main"}]),
        encoding="utf-8")
    return repo, map_path, private


def _ids(text):
    import review_places as rp
    return sorted(item.split()[0] for item in rp.digest_items(text)[1])


def test_a_run_of_late_places_carries_its_places_digest_and_leads_as_a_sweep_part(tmp_path, capsys):
    """The user, 2026-12-15, "Same as a sweep part": a run of an area's late places and a sweep's own late run carry
    in digest.md the items that name their places, every other item of their areas in digest-more.md, and of the
    short list only the leads in a place's function (a tool server's place: its whole file)."""
    repo, map_path, private = _late_tree(tmp_path)
    for pid, lead in (("late-core", ("PLR0912", 12)), ("late-SW2", ("C901", 6))):
        code, text, _ = run(capsys, "packet", pid, "--private", private, "--repo", repo, "--map", map_path)
        assert code == 0, text
        folder = private / "packets" / pid
        digest = (folder / "digest.md").read_text(encoding="utf-8")
        more = (folder / "digest-more.md").read_text(encoding="utf-8")
        assert _ids(digest) == ["D-core-3", "K-core-1"] and _ids(more) == ["D-core-2", "D-core-4"], pid
        assert more.startswith("# The digest's other items of your areas: search them before you call something")
        assert "digest items kept: 2 of 4, the other 2 in digest-more.md" in text, pid
        leads = json.loads((folder / "leads.json").read_text(encoding="utf-8"))["leads"]
        assert [(x["rule"], x["line"]) for x in leads] == [lead], pid  # the place's function only
    code, text, _ = run(capsys, "packet", "late-tools", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 0, text
    folder = private / "packets" / "late-tools"
    assert _ids((folder / "digest.md").read_text(encoding="utf-8")) == ["D-tools-1"]
    assert _ids((folder / "digest-more.md").read_text(encoding="utf-8")) == ["D-tools-2"]
    # a tool server's place keeps its kind in the area's run: the lead below main rides along, not 5 lines of line 1
    assert [(x["rule"], x["line"]) for x in json.loads((folder / "leads.json").read_text())["leads"]] == [("C901", 10)]


def test_the_two_digest_files_hold_every_line_after_the_head(tmp_path, capsys):
    """A digest file with a byte-order mark and no head, a continuation left unindented, a heading between items and
    an indented run-on line shaped like an id: every line is in one of the two files once, with its item."""
    from collections import Counter
    repo, map_path, private = _late_tree(tmp_path)
    source = ("\ufeffK-core-1 [core] beta.load gives None, decided\nlazy words of the first item\n"
              "## A heading between items\nD-core-2 [core] alpha.outer is decided\n"
              "  - D-core-9 [core] beta.load again, said under it\nX-core-7 [core] Box.grow is parked\n")
    (private / "digest" / "core.md").write_text(source, encoding="utf-8")
    (private / "digest" / "core-more.md").unlink()
    code, text, _ = run(capsys, "packet", "late-SW2", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 0, text
    folder = private / "packets" / "late-SW2"
    digest = (folder / "digest.md").read_text(encoding="utf-8").splitlines()
    more = (folder / "digest-more.md").read_text(encoding="utf-8").splitlines()
    lines = Counter(digest + more)
    assert all(lines[ln] == 1 for ln in source.lstrip("\ufeff").splitlines()), (digest, more)
    # the item that names save's file through its run-on line goes whole into digest.md, the lazy line with its item
    assert {"lazy words of the first item", "## A heading between items", "D-core-2 [core] alpha.outer is decided",
            "  - D-core-9 [core] beta.load again, said under it"} <= set(digest)
    assert "X-core-7 [core] Box.grow is parked" in more
    assert "digest items kept: 2 of 3, the other 1 in digest-more.md" in text


def test_digest_more_says_when_no_item_is_left(tmp_path, capsys):
    """digest-more.md says so where every item names a place, and where the areas' digest files hold no item."""
    repo, map_path, private = _late_tree(tmp_path)
    (private / "digest" / "core.md").write_text("K-core-1 [core] beta.load gives None\n", encoding="utf-8")
    (private / "digest" / "core-more.md").write_text("D-core-3 [core] core/beta.py in the overflow\n",
                                                    encoding="utf-8")
    code, text, _ = run(capsys, "packet", "late-SW2", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 0 and "digest items kept: 2 of 2, the other 0 in digest-more.md" in text, text
    more = (private / "packets" / "late-SW2" / "digest-more.md").read_text(encoding="utf-8").splitlines()
    assert more[0].startswith("# The digest's other items") and \
        more[-1] == "(none: every item of your areas' digests names one of your places)"
    (private / "digest" / "core.md").write_text("# A made-up digest with a head and no item\n", encoding="utf-8")
    (private / "digest" / "core-more.md").unlink()
    code, text, _ = run(capsys, "packet", "late-SW2", "--private", private, "--repo", repo, "--map", map_path)
    more = (private / "packets" / "late-SW2" / "digest-more.md").read_text(encoding="utf-8").splitlines()
    assert code == 0 and more[-1] == "(none: your areas' digest files hold no item)", (text, more)


def test_each_run_of_an_areas_late_places_carries_its_own_digest_and_leads(tmp_path, capsys):
    """`late-<area>-p<k>`: each run of an area's late places takes the digest items and the leads of its own places."""
    repo, map_path, private = _late_tree(tmp_path)
    start = json.loads((private / "late" / "changed.json").read_text(encoding="utf-8"))["since"]
    places = [{"file": "core/alpha.py", "function": "outer", "line": 8, "what": "made up", "area": "core"},
              {"file": "core/beta.py", "function": "load", "line": 14, "what": "made up", "area": "core"}]
    (private / "late" / "changed.json").write_text(json.dumps({
        "since": start, "picked": [start], "units": [], "places": {"SW6": places},
        "cost": {"sweeps_with_their_own_run": []}}), encoding="utf-8")
    for pid, first, second, lead in (("late-core-p1", ["D-core-2"], ["D-core-3", "D-core-4", "K-core-1"], ("F811", 9)),
                                     ("late-core-p2", ["D-core-3", "K-core-1"], ["D-core-2", "D-core-4"],
                                      ("PLR0912", 12))):
        code, text, _ = run(capsys, "packet", pid, "--private", private, "--repo", repo, "--map", map_path,
                            "--per-run", "1")
        assert code == 0, text
        folder = private / "packets" / pid
        assert "(part {} of 2)".format(pid[-1]) in (folder / "job.md").read_text(encoding="utf-8")
        assert _ids((folder / "digest.md").read_text(encoding="utf-8")) == first, pid
        assert _ids((folder / "digest-more.md").read_text(encoding="utf-8")) == second, pid
        leads = json.loads((folder / "leads.json").read_text(encoding="utf-8"))["leads"]
        assert [(x["rule"], x["line"]) for x in leads] == [lead], pid


def test_a_read_of_late_code_keeps_a_units_digest_and_leads(tmp_path, capsys):
    """A read of late code (`late-<unit>`) is a unit's packet: its area's two files as they are, its files' leads."""
    import re
    repo, map_path, private = _late_tree(tmp_path)
    code, text, _ = run(capsys, "packet", "late-U1", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 0, text
    folder = private / "packets" / "late-U1"
    for name, stem, source in (("digest.md", "core.md", CORE_DIGEST), ("digest-more.md", "core-more.md", CORE_MORE)):
        got = (folder / name).read_text(encoding="utf-8")
        assert re.fullmatch(r"<!-- [^\n]*" + re.escape(stem) + r" -->\n" + re.escape(source) + r"\n", got), got
    leads = json.loads((folder / "leads.json").read_text(encoding="utf-8"))["leads"]
    assert [(x["rule"], x["line"]) for x in leads] == [("C901", 6), ("PLR0912", 12), ("", 18), ("F811", 9)]
    assert "digest items kept" not in text
