"""tools/review_units.py `changed`, `places --since` and the catch-up's packet and account (tools/review_changed.py)
on a made-up history: a changed function, a moved function with the same body, a changed nested function, a new
file, a commit not picked, and the share of a unit's lines that are late."""

import json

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
    assert u1["share"] == round(3 / lines, 3) and not u1["whole"]
    assert data["cost"]["reads"] == ["U1"] and data["cost"]["runs"] >= 4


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
    code, text, _ = run(capsys, "changed", "--since", start, "--picked", p1, "--repo", repo, "--map", map_path,
                        "--sweeps", sweeps, "--out", private / "late")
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
    code, text, _ = run(capsys, "changed", "--since", start, "--picked", p1, "--repo", repo, "--map", map_path,
                        "--out", private / "late", "--sweeps", _sweeps(tmp_path))
    assert code == 0, text
    units = {u["id"]: u for u in json.loads((private / "late" / "changed.json").read_text())["units"]}
    assert [x["name"] for x in units["U2b"]["late"]] == ["create_app.second"]
    assert "U2a" not in units  # no late or changed code in the first half
    assert units["U2b"]["late_lines"] == 1 and units["U2"]["late_lines"] == 1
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
