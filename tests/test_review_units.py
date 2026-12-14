"""tools/review_units.py on made-up git repositories (tests/test_review_units_tree.py): `check`, `sizes`, `ledger`,
`validate` and the guard on where the tool writes. The other commands: tests/test_review_units_measures.py and
tests/test_review_units_places.py."""

import json
import os
import re
import shutil
import textwrap

import pytest

from test_review_units_tree import REPO, make_repo, run, unit_map, commit

import review_common as rc
import review_units


# ---------------------------------------------------------------- check

def test_check_passes_on_the_made_up_tree(tmp_path, capsys):
    repo, map_path, _ = make_repo(tmp_path)
    code, out, _ = run(capsys, "check", "--repo", repo, "--map", map_path)
    assert code == 0, out
    assert "no problem" in out
    assert "in units 5 in 4 units; outside 4 (tests 1, docs 1, instructions 2)" in out


def test_check_names_a_file_without_an_owner(tmp_path, capsys):
    repo, map_path, _ = make_repo(tmp_path, {"misc/stray.txt": "x\n"})
    code, out, _ = run(capsys, "check", "--repo", repo, "--map", map_path)
    assert code == 1
    assert "PROBLEM no owner: misc/stray.txt" in out


def test_check_names_a_file_with_two_owners(tmp_path, capsys):
    m = unit_map()
    m["units"][2]["patterns"].append("*/beta.py")  # as many fixed characters as core/*.py: a tie
    repo, map_path, _ = make_repo(tmp_path, the_map=m)
    code, out, _ = run(capsys, "check", "--repo", repo, "--map", map_path)
    assert code == 1
    assert "PROBLEM two owners ['U1', 'U3']: core/beta.py" in out


def test_check_names_a_pattern_that_owns_nothing(tmp_path, capsys):
    m = unit_map()
    m["units"][0]["patterns"].append("core/missing_*.py")
    repo, map_path, _ = make_repo(tmp_path, the_map=m)
    code, out, _ = run(capsys, "check", "--repo", repo, "--map", map_path)
    assert code == 1
    assert "PROBLEM pattern owns no file: U1 core/missing_*.py" in out


def test_check_names_a_missing_rule_code_map_and_test(tmp_path, capsys):
    m = unit_map()
    m["units"][0].update(rules=["core-rule", "no-such-rule"], code_map="nowhere.md", tests=["alpha", "absent"])
    repo, map_path, _ = make_repo(tmp_path, the_map=m)
    code, out, _ = run(capsys, "check", "--repo", repo, "--map", map_path)
    assert code == 1
    assert "PROBLEM no such rule: U1 no-such-rule" in out
    assert "PROBLEM no such code map: U1 nowhere.md" in out
    assert "PROBLEM no such test file: U1 absent" in out
    assert "no such test file: U1 alpha" not in out


def test_an_exact_path_beats_a_pattern_and_the_longer_pattern_wins():
    m = unit_map()
    m["units"][2]["patterns"] = ["core/beta.py", "core/al*.py"]  # exact, and longer than core/*.py
    of, problems = rc.owners(m, ["core/alpha.py", "core/beta.py", "core/gamma.py"])
    assert of == {"core/alpha.py": "U3", "core/beta.py": "U3", "core/gamma.py": "U1"}
    assert not [p for p in problems if "core/" in p]  # the other units' patterns own nothing in this list
    assert rc.weight("core/beta.py") > rc.weight("core/al*.py") > rc.weight("core/*.py")
    assert rc.map_regex("core/**").match("core/a/b/c.py") and not rc.map_regex("core/*").match("core/a/b.py")


def test_check_compares_the_maps_files_at_its_own_commit(tmp_path, capsys):
    repo, map_path, sha = make_repo(tmp_path)
    m = unit_map(commit=sha[:8])
    m["units"][0].update(files=[["core/alpha.py", 1], ["core/beta.py", 19]], lines=20)
    with open(map_path, "w", encoding="utf-8") as f:
        json.dump(m, f)
    code, out, _ = run(capsys, "check", "--repo", repo, "--map", map_path)
    assert code == 1
    alpha_lines = len((repo / "core" / "alpha.py").read_text(encoding="utf-8").splitlines())
    assert f"PROBLEM the map's lines differ: U1 core/alpha.py 1 against {alpha_lines}" in out


def test_check_reads_the_commit_not_the_folder(tmp_path, capsys):
    repo, map_path, first = make_repo(tmp_path)
    commit(repo, {"misc/later.txt": "x\n"}, "A later file")
    (repo / "misc" / "untracked.txt").write_text("y\n")
    code, out, _ = run(capsys, "check", "--repo", repo, "--map", map_path, "--commit", first)
    assert code == 0, out
    code, out, _ = run(capsys, "check", "--repo", repo, "--map", map_path)
    assert code == 1 and "no owner: misc/later.txt" in out and "untracked" not in out


def test_check_names_a_half_whose_name_is_not_in_its_file(tmp_path, capsys):
    m = unit_map()
    m["units"][1]["parts"][1] = "U2b, from the route /api/nowhere to the end"
    repo, map_path, _ = make_repo(tmp_path, the_map=m)
    code, out, _ = run(capsys, "check", "--repo", repo, "--map", map_path)
    assert code == 1
    assert "PROBLEM U2: the route /api/nowhere where U2b begins is not in the file" in out


# ---------------------------------------------------------------- sizes

def test_outline_gives_nested_functions_their_own_range():
    from test_review_units_tree import ALPHA
    fns, note = rc.python_outline(ALPHA)
    assert note is None
    by = {f.name: f for f in fns}
    assert set(by) == {"outer", "outer.inner", "Box", "Box.grow", "Box.shrink", "long_one"}
    assert (by["outer"].start, by["outer"].end) == (7, 11)
    assert (by["outer.inner"].start, by["outer.inner"].end, by["outer.inner"].parent) == (9, 10, "outer")
    assert by["outer"].own == 5 - 2  # without the inner function's two lines
    assert by["Box"].kind == "class" and by["Box.grow"].kind == "method"
    assert by["outer"].doc == "Adds one, by an inner helper."


def test_sizes_cuts_a_file_in_two_at_the_maps_name(tmp_path, capsys):
    repo, map_path, _ = make_repo(tmp_path)
    out_dir = tmp_path / "out"
    code, out, _ = run(capsys, "sizes", "--repo", repo, "--map", map_path, "--out", out_dir, "--unit", "U2")
    assert code == 0, out
    data = json.loads((out_dir / "sizes.json").read_text(encoding="utf-8"))
    u2 = next(u for u in data["units"] if u["id"] == "U2")
    app = (repo / "web" / "app.py").read_text(encoding="utf-8").splitlines()
    second = next(i for i, line in enumerate(app, 1) if '"/api/second"' in line)
    assert [(h["id"], h["start"], h["end"]) for h in u2["parts"]] == [("U2a", 1, second - 1),
                                                                         ("U2b", second, len(app))]
    assert u2["lines"] == len(app)
    names = [f["name"] for f in u2["file_list"][0]["functions"]]
    assert "create_app.second" in names and "create_app.guard" in names
    assert "create_app.second" in out  # --unit prints the functions


def test_sizes_counts_lines_and_tokens_per_unit(tmp_path, capsys):
    repo, map_path, _ = make_repo(tmp_path, {"viewer/src/table.npz": "\0binary\n\n\n"})
    out_dir = tmp_path / "out"
    code, out, _ = run(capsys, "sizes", "--repo", repo, "--map", map_path, "--out", out_dir)
    assert code == 0, out
    data = json.loads((out_dir / "sizes.json").read_text(encoding="utf-8"))
    u1 = next(u for u in data["units"] if u["id"] == "U1")
    texts = [(repo / "core" / n).read_bytes() for n in ("alpha.py", "beta.py")]
    assert u1["lines"] == sum(t.count(b"\n") for t in texts)
    assert u1["files"] == 2
    assert u1["tokens"] == round(sum(len(t) for t in texts) / rc.BYTES_PER_TOKEN)
    u4 = next(u for u in data["units"] if u["id"] == "U4")
    widget = (repo / "viewer" / "src" / "widget.ts").read_bytes()
    assert (u4["files"], u4["lines"]) == (2, widget.count(b"\n"))  # the data file's lines are not counted
    npz = next(f for f in u4["file_list"] if f["path"] == "viewer/src/table.npz")
    assert npz["data"] and npz["lines"] is None


def test_sizes_without_the_compiler_says_so_and_goes_on(tmp_path, capsys):
    repo, map_path, _ = make_repo(tmp_path)  # the made-up repository has no viewer/node_modules
    code, out, _ = run(capsys, "sizes", "--repo", repo, "--map", map_path)
    assert code == 0
    notes = [line for line in out.splitlines() if line.startswith("NOTE")]
    assert len(notes) == 1 and "without functions" in notes[0]


def test_the_viewers_functions_by_the_compiler():
    if shutil.which("node") is None or not os.path.isfile(
            os.path.join(REPO, "viewer", "node_modules", "typescript", "dist", "api", "sync", "api.js")):
        pytest.skip("Node or the TypeScript compiler in viewer/node_modules is missing")
    from test_review_units_tree import WIDGET
    found, note = rc.ts_outlines(REPO, {"viewer/src/widget.ts": WIDGET})
    assert note is None, note
    by = {f.name: f for f in found["viewer/src/widget.ts"]}
    assert set(by) == {"draw", "draw.twice", "Panel", "Panel.open"}  # the anonymous listener belongs to open
    assert (by["draw"].start, by["draw"].end) == (1, 4)
    assert (by["draw.twice"].start, by["draw.twice"].end) == (2, 2)
    assert by["Panel"].kind == "class" and by["Panel.open"].kind == "method"


# ---------------------------------------------------------------- the guard on where the tool writes

def test_the_tool_refuses_to_write_into_a_tracked_tree(tmp_path, capsys):
    repo, map_path, _ = make_repo(tmp_path)
    with pytest.raises(rc.Refused, match="tracked tree"):
        rc.private_dir(str(repo / "docs" / "out"))
    with pytest.raises(rc.Refused):
        rc.private_dir(str(repo))
    code, _, err = run(capsys, "sizes", "--repo", repo, "--map", map_path, "--out", repo / "core")
    assert code == 2 and "refused" in err
    assert not os.path.exists(repo / "core" / "sizes.json")
    assert rc.private_dir(str(repo / "local" / "review")) == str(repo / "local" / "review")  # ignored: fine
    assert rc.private_dir(str(tmp_path / "elsewhere")) == str(tmp_path / "elsewhere")
    code, _, err = run(capsys, "ledger", "--private", repo / "docs", "--id", "U1", "--kind", "unit read",
                       "--stage", "2", "--state", "planned")
    assert code == 2 and "refused" in err and not os.path.exists(repo / "docs" / "ledger.json")


# ---------------------------------------------------------------- ledger

def test_ledger_adds_updates_and_prints(tmp_path, capsys):
    private = tmp_path / "private"
    code, out, _ = run(capsys, "ledger", "--private", private, "--id", "SW2p1", "--kind", "sweep", "--stage", "1",
                       "--state", "planned", "--commit", "abcdef1234")
    assert code == 0, out
    code, out, _ = run(capsys, "ledger", "--private", private, "--id", "SW2p1", "--state", "returned",
                       "--tokens", "120000", "--findings", "A=0,B=2,C=5", "--file", "findings/SW2p1.json")
    assert code == 0
    rows = json.loads((private / "ledger.json").read_text(encoding="utf-8"))
    assert len(rows) == 1
    row = rows[0]
    assert (row["id"], row["kind"], row["stage"], row["state"], row["tokens"], row["commit"]) == \
        ("SW2p1", "sweep", "1", "returned", 120000, "abcdef1234")
    assert row["findings"] == {"A": 0, "B": 2, "C": 5} and row["files"] == ["findings/SW2p1.json"]
    assert set(row) == set(review_units.LEDGER_FIELDS)
    code, out, _ = run(capsys, "ledger", "--private", private)
    assert code == 0
    assert "1 rows: returned 1" in out
    assert "| SW2p1 | sweep | 1 | abcdef1234 | returned |" in out


def test_ledger_refuses_an_unknown_state_kind_or_stage(tmp_path, capsys):
    private = tmp_path / "private"
    for option, value in (("--state", "half done"), ("--kind", "review"), ("--stage", "7")):
        args = {"--kind": "sweep", "--stage": "1", "--state": "planned"}
        args[option] = value
        code, _, err = run(capsys, "ledger", "--private", private, "--id", "SW1p1",
                           *[x for kv in args.items() for x in kv])
        assert code == 2 and "unknown" in err and value in err
    assert not (private / "ledger.json").exists()


# ---------------------------------------------------------------- the pairs of spec.md, section 6

def _section(path, heading):
    with open(os.path.join(REPO, *path.split("/")), encoding="utf-8") as f:
        text = f.read()
    return text.split(heading, 1)[1].split("\n## ", 1)[0]


def test_the_findings_fields_are_those_of_common_md():
    """instructions/common.md's table of the finding and the fields validate checks."""
    table = _section("docs/code-review/instructions/common.md", "## The finding")
    rows = [line.split("|")[1] for line in table.splitlines() if line.startswith("| `")]
    named = [name for cell in rows for name in re.findall(r"`(\w+)`", cell)]
    assert named == list(review_units.FIELDS)
    nullable = [re.findall(r"`(\w+)`", line.split("|")[1])[0] for line in table.splitlines()
                if line.startswith("| `") and "null" in line.split("|")[2]]
    assert set(review_units.NULLABLE) <= set(nullable)


def test_the_ledgers_states_and_kinds_are_those_of_templates_md():
    """instructions/templates.md's ledger and the states and kinds ledger accepts (the stages of section 3.2)."""
    table = _section("docs/code-review/instructions/templates.md", "## The ledger")
    state = next(line for line in table.splitlines() if line.startswith("| `state`"))
    assert re.findall(r"`([a-z ]+)`", state.split("|")[2]) == list(review_units.STATES)
    kind = next(line for line in table.splitlines() if line.startswith("| `kind`"))
    assert all(k in kind for k in review_units.KINDS) and "`catch-up`" in kind and "0 to 5" in kind


# ---------------------------------------------------------------- validate

def _finding(**changes):
    f = {"id": "U1-1", "commit": "abcdef1", "file": "core/beta.py", "symbol": "load", "lines": "10-15",
         "lens": "reliability", "family": "SW6", "what": "A broken file reads as no data.",
         "input": "a file cut after its first byte", "consequence": "the saved state is lost without a word",
         "grade": "B", "bites": "local", "evidence": "read-only", "known": None,
         "changes": {"results": "no", "stored_data": "no", "pair": None}, "private": False,
         "test": "a cut file makes load raise", "fix": None}
    f.update(changes)
    return f


def _validate(tmp_path, capsys, findings, account=None, *extra):
    path = tmp_path / "findings.json"
    path.write_text(json.dumps(findings), encoding="utf-8")
    argv = ["validate", path, *extra]
    if account is not None:
        (tmp_path / "account.md").write_text(account, encoding="utf-8")
        argv += ["--account", tmp_path / "account.md"]
    return run(capsys, *argv)


# core/alpha.py's six entries: outer, outer.inner, the class Box (one entry), Box.grow, Box.shrink, long_one
ACCOUNT = """core/alpha.py: 6 of 6
long_one: the sum could overflow nothing; fine
core/beta.py: 3 of 3
END unit=U1 files=2 functions=9/9 findings=1 claims=1
"""


def test_validate_passes_a_good_findings_file_and_account(tmp_path, capsys):
    repo, map_path, sha = make_repo(tmp_path)
    claim = {"id": "U1-C1", "addressed_to": "web/app.py create_app", "what": "the caller checks the path"}
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), claim], ACCOUNT,
                             "--repo", repo, "--map", map_path)
    assert code == 0, out
    assert "no problem" in out


def test_validate_names_a_missing_field_and_a_wrong_grade(tmp_path, capsys):
    f = _finding(grade="D")
    del f["consequence"]
    code, out, _ = _validate(tmp_path, capsys, [f, _finding(id="U1-2", lens="taste", known="not an id")])
    assert code == 1
    assert "PROBLEM finding 1 (U1-1): missing field `consequence`" in out
    assert "PROBLEM finding 1 (U1-1): wrong grade 'D' (A, B or C)" in out
    assert "unknown lens 'taste'" in out and "`known` is null or a digest id" in out


def test_validate_checks_nulls_ids_and_claims(tmp_path, capsys):
    findings = [_finding(id="U1-x", symbol=None), {"id": "U1-C1", "what": "x", "grade": "B"}, _finding(id="U1-2"),
                _finding(id="U1-2")]
    code, out, _ = _validate(tmp_path, capsys, findings)
    assert code == 1
    assert "the id 'U1-x' is not <sweep part or unit id>-<n>" in out
    assert "`symbol` is null" in out
    assert "a claim needs `addressed_to`" in out and "a claim carries no grade" in out
    assert "the id U1-2 is given twice" in out


def test_validate_names_a_function_the_maps_files_lack(tmp_path, capsys):
    """A line in a function's form (a bullet or a line range after the name) names a function; one the outline
    lacks is a problem. A bare `name: text` the outline lacks is prose (below)."""
    repo, map_path, sha = make_repo(tmp_path)
    for line in ("- no_such_function: the sum", "no_such_function (25-72): the sum"):
        account = ACCOUNT.replace("long_one: the sum", line)
        code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), {"id": "U1-C1", "addressed_to": "x",
                                                                               "what": "y"}],
                                 account, "--repo", repo, "--map", map_path)
        assert code == 1, line
        assert "PROBLEM the account names the function no_such_function, which the map's files of U1 lack" in out
        assert "PROBLEM long_one (48 lines): a function over 40 lines without its line" in out


def test_validate_checks_the_counts_against_the_outline(tmp_path, capsys):
    repo, map_path, sha = make_repo(tmp_path)
    account = ACCOUNT.replace("core/alpha.py: 6 of 6", "core/alpha.py: 6 of 7").replace("9/9", "9/10")
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), {"id": "U1-C1", "addressed_to": "x",
                                                                           "what": "y"}],
                             account, "--repo", repo, "--map", map_path)
    assert code == 1
    assert "PROBLEM core/alpha.py: the account counts 7 entries, the outline has 6" in out


def test_validate_names_a_missing_closing_line(tmp_path, capsys):
    repo, map_path, sha = make_repo(tmp_path)
    account = "\n".join(ACCOUNT.splitlines()[:-1])
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8])], account, "--repo", repo, "--map",
                             map_path)
    assert code == 1
    assert "PROBLEM the closing line (END unit=... or END sweep=...) is missing: the report counts as cut" in out


def test_validate_checks_a_sweeps_closing_line(tmp_path, capsys):
    account = ("| core/beta.py | save | 5 | fine: written once |\n| core/beta.py | load | 10 | fault SW2p1-1 |\n"
               "| core/alpha.py | outer | 7 | unclear: the caller |\n"
               "END sweep=SW2 part=p1 places=3/4 findings=1\n")
    code, out, _ = _validate(tmp_path, capsys, [_finding(id="SW2p1-1", family="SW2")], account)
    assert code == 0, out
    places = tmp_path / "SW2.json"
    four = [_place("core/beta.py", "save", 5), _place("core/beta.py", "load", 10), _place("core/alpha.py", "outer", 7),
            _place("core/beta.py", "use", 19)]
    places.write_text(json.dumps({"parts": [{"id": "SW2p1", "places": four}, {"id": "SW2p2", "places": four[:1]}]}))
    code, out, _ = _validate(tmp_path, capsys, [_finding(id="SW2p1-1", family="SW2")], account, "--places", places)
    assert code == 0, out  # part=p1 of SW2 is the part SW2p1 of the places file, of 4 places
    assert "NOTE 1 places of SW2p1 without a row, as the closing line says: core/beta.py:19 (use)" in out
    places.write_text(json.dumps({"parts": [{"id": "SW2p1", "places": four + [_place("core/beta.py", "use", 18)]}]}))
    code, out, _ = _validate(tmp_path, capsys, [_finding(id="SW2p1-1", family="SW2")], account, "--places", places)
    assert code == 1 and "the closing line says 4 places given, the places file has 5" in out
    code, out, _ = _validate(tmp_path, capsys, [_finding(id="SW2p1-1", family="SW2")],
                             account.replace("places=3/4 findings=1", "places=2/4 findings=2"))
    assert code == 1
    assert "the closing line says findings=2, the findings file holds 1" in out
    assert "the closing line says 2 places judged, the table gives a verdict in 3 rows" in out


def _claim():
    return {"id": "U1-C1", "addressed_to": "x", "what": "y"}


def _place(file, function, line):
    return {"file": file, "function": function, "line": line, "kind": "write_open", "what": "a made-up write"}


def test_validate_wants_the_names_of_functions_not_read(tmp_path, capsys):
    repo, map_path, sha = make_repo(tmp_path)
    account = ACCOUNT.replace("core/alpha.py: 6 of 6", "core/alpha.py: 4 of 6").replace("9/9", "7/9")
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), _claim()], account, "--repo", repo,
                             "--map", map_path)
    assert code == 1 and "core/alpha.py: 2 entries not read, the account names 0 of them" in out
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), _claim()],
                             account + "not read: Box.grow, `Box.shrink`\n", "--repo", repo, "--map", map_path)
    assert code == 0, out


def test_validate_wants_the_ids_of_the_closing_lines_run(tmp_path, capsys):
    repo, map_path, sha = make_repo(tmp_path)
    account = "web/app.py: 3 of 3\nEND unit=U2b files=1 functions=3/3 findings=1 claims=0\n"
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8])], account, "--repo", repo, "--map", map_path)
    assert code == 1 and "the id U1-1 is not of the run U2b the closing line names" in out


def test_validate_takes_prose_lines_and_a_closing_line_in_backticks(tmp_path, capsys):
    repo, map_path, sha = make_repo(tmp_path)
    account = "Summary: every function read.\n" + ACCOUNT.replace("END unit", "`END unit").rstrip() + "`\n"
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), _claim()], account, "--repo", repo,
                             "--map", map_path)
    assert code == 0, out
    sweep = ("| core/beta.py | save | 5 | fine: written once |\n| core/beta.py | load | 10 | fault SW2p1-1 |\n"
             "The rest was fine.\nEND sweep=SW2 part=p1 places=2/2 findings=1\n")
    code, out, _ = _validate(tmp_path, capsys, [_finding(id="SW2p1-1", family="SW2")], sweep)
    assert code == 0, out


def test_validate_the_form_of_a_run_of_late_places(tmp_path, capsys):
    account = ("| core/beta.py | load | 10 | SW6 | fine: the handler records |\n"
               "| core/alpha.py | outer | 7 | SW2 | fault late-core-1 |\n"
               "END sweep=late part=late-core places=2/2 findings=1\n")
    code, out, _ = _validate(tmp_path, capsys, [_finding(id="late-core-1", family="SW2")], account)
    assert code == 0, out
    code, out, _ = _validate(tmp_path, capsys, [_finding(id="late-web-1", family="SW2")],
                             account.replace("fault late-core-1", "fault late-web-1"))
    assert code == 1 and "is not of the run late-core" in out


def test_validate_without_the_compiler_says_so_and_spares_the_account(tmp_path, capsys):
    repo, map_path, sha = make_repo(tmp_path)  # no viewer/node_modules: the viewer's outline cannot be made
    account = "viewer/src/widget.ts: 4 of 4\nEND unit=U4 files=1 functions=4/4 findings=0 claims=0\n"
    code, out, _ = _validate(tmp_path, capsys, [], account, "--repo", repo, "--map", map_path, "--commit", sha)
    assert code == 0, out
    assert "NOTE the outline could not be made, so these files are not checked against it" in out


def test_validate_checks_the_closing_lines_sums(tmp_path, capsys):
    repo, map_path, sha = make_repo(tmp_path)
    account = ACCOUNT.replace("functions=9/9", "functions=8/9")
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), _claim()], account, "--repo", repo,
                             "--map", map_path)
    assert code == 1 and "the closing line says functions=8/9, the file lines sum to 9/9" in out


def test_validate_checks_bites_evidence_changes_and_private(tmp_path, capsys):
    bad = _finding(bites="everyone", evidence="I think so", changes={"results": "maybe", "stored_data": "no"},
                   private="no")
    code, out, _ = _validate(tmp_path, capsys, [bad])
    assert code == 1
    for text in ("`bites` is not one of", "`evidence` is read-only or existing-test", "`changes.results` is yes, no "
                 "or unknown", "`changes.pair` is a pair's name or null", "`private` is true or false"):
        assert text in out, text
    good = _finding(bites=["public", "local"], evidence="existing-test: tests/test_x.py::test_y")
    code, out, _ = _validate(tmp_path, capsys, [good])
    assert code == 0, out


def test_check_names_a_first_half_that_ends_after_the_cut(tmp_path, capsys):
    m = unit_map()
    m["units"][1]["parts"][0] = "U2a, from the top to the class Hub: everything"
    repo, map_path, _ = make_repo(tmp_path, the_map=m)
    code, out, _ = run(capsys, "check", "--repo", repo, "--map", map_path)
    assert code == 1 and "PROBLEM U2: the class Hub where U2a ends lies after the cut" in out


def test_ledger_refuses_a_change_without_its_row(tmp_path, capsys):
    private = tmp_path / "private"
    for args in (("--findings", "A=1"), ("--file", "x.json"), ("--stops", "1"), ("--model", "m"), ("--effort", "high")):
        code, _, err = run(capsys, "ledger", "--private", private, *args)
        assert code == 2 and "names its row with --id" in err, args
    assert not (private / "ledger.json").exists()


def test_the_guard_follows_a_junction_and_refuses_ids_that_are_paths(tmp_path, capsys):
    import subprocess
    repo, map_path, _ = make_repo(tmp_path)
    (repo / "local").mkdir()
    link = repo / "local" / "link"
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(repo / "docs")], check=True, capture_output=True)
    else:
        os.symlink(str(repo / "docs"), str(link), target_is_directory=True)
    try:
        with pytest.raises(rc.Refused, match="tracked tree"):
            rc.private_dir(str(link / "out"))
        assert not (repo / "docs" / "out").exists()
    finally:
        os.rmdir(str(link)) if os.name == "nt" else os.unlink(str(link))  # the link only, never its target
    private = repo / "local" / "cr"
    for bad in ("late-x/../../docs/evil", "U1/../x", "..", "a b"):
        code, _, err = run(capsys, "packet", bad, "--private", private, "--repo", repo, "--map", map_path)
        assert code == 2 and "is not an id" in err, bad
    code, _, err = run(capsys, "packet", "late-nowhere", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 2 and "names no unit, sweep or area" in err
    assert not (repo / "docs" / "evil").exists() and not (private / "packets").exists()


PANEL = "def ProfilePanel(rows):\n    total = 0\n" + "".join(f"    total += rows[{i}]\n" for i in range(42)) + \
    "    return total\n"


def test_validate_takes_a_camel_case_function_by_the_outline(tmp_path, capsys):
    repo, map_path, sha = make_repo(tmp_path, {"core/panel.py": PANEL})
    account = ACCOUNT.replace("core/beta.py: 3 of 3", "core/beta.py: 3 of 3\ncore/panel.py: 1 of 1\n"
                              "ProfilePanel: the sum of rows it is not given").replace(
        "files=2 functions=9/9", "files=3 functions=10/10")
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), _claim()], account, "--repo", repo,
                             "--map", map_path)
    assert code == 0, out  # a function of the outline, though it reads like a word
    prose = "\nGitHub: the provider's page was not opened.\nSQLite: no database in this unit.\nSummary: all read.\n"
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), _claim()], prose + account,
                             "--repo", repo, "--map", map_path)
    assert code == 0, out  # prose lines outside a file's block of function lines
    # directly under a file's line, a bare `Word: text` the outline lacks is prose too (N7 of the tool's 4th review)
    under = account.replace("ProfilePanel: the sum", "Windows: a remark of prose\nProfilePanel: the sum")
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), _claim()], under, "--repo", repo,
                             "--map", map_path)
    assert code == 0, out
    in_form = account.replace("ProfilePanel: the sum", "- NoSuchHelper: a function no file has\nProfilePanel: the sum")
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), _claim()], in_form, "--repo", repo,
                             "--map", map_path)
    assert code == 1 and "names the function NoSuchHelper, which the map's files of U1 lack" in out


def test_the_guard_refuses_an_ignored_folder_that_holds_tracked_files(tmp_path):
    from test_review_units_tree import git
    repo, map_path, _ = make_repo(tmp_path)
    (repo / "local").mkdir()
    (repo / "local" / "kept.txt").write_text("forced into the index\n", encoding="utf-8")
    git(repo, "add", "-f", "local/kept.txt")
    git(repo, "commit", "-q", "-m", "a tracked file in an ignored folder")
    with pytest.raises(rc.Refused, match="tracked tree"):
        rc.private_dir(str(repo / "local"))
    assert rc.private_dir(str(repo / "local" / "other")) == str(repo / "local" / "other")


def test_validate_reads_a_half(tmp_path, capsys):
    repo, map_path, sha = make_repo(tmp_path)
    account = "web/app.py: 3 of 3\nEND unit=U2b files=1 functions=3/3 findings=0 claims=0\n"
    code, out, _ = _validate(tmp_path, capsys, [], account, "--repo", repo, "--map", map_path, "--commit", sha)
    assert code == 0, out  # create_app.second, the class Hub and Hub.send begin in the second half
    # create_app begins in the first half: its entry is that half's, though its opening part travels with U2b
    account = "web/app.py: 4 of 4\nEND unit=U2b files=1 functions=4/4 findings=0 claims=0\n"
    code, out, _ = _validate(tmp_path, capsys, [], account, "--repo", repo, "--map", map_path, "--commit", sha)
    assert code == 1 and "web/app.py: the account counts 4 entries, the outline has 3" in out


# ---------------------------------------------------------------- validate: the accounts readers write
# Made-up copies of the shapes the pilot's readers wrote (instructions/common.md, "The form, exactly"); no real
# file, function or finding.

def test_validate_reads_lines_of_several_ranges_and_files():
    for value in (12, [12, 40], "12", "12-40", "12–40", "12-40, 88-91", "12-14, 30-31, 77", "12-20; 60-64",
                  "5-9; shop/io.py 70; shop/sub/tiles.py 21, 33", "10-20, 40-50; tiles.py 7-9"):
        assert review_units._lines_ok(value), value
    for value in ("about 120", "12-", "40-12", "12-40 and 88", "", "12-40;", "see above", [40, 12], 0,
                  "12-40, 50-45", "io.py", "12-40; io.py", "0", "0-0", "0-12", "12-40, 0", "5; io.py 0"):
        assert not review_units._lines_ok(value), value


def test_validate_checks_a_findings_lines_against_the_commit(tmp_path, capsys):
    """With an account the commit is known: a file a finding names that the commit lacks, and a line beyond a
    file's end, are problems; a base name one tracked file has is that file. Without an account, the form only."""
    repo, map_path, sha = make_repo(tmp_path)

    def check(lines, **changes):
        finding = _finding(commit=sha[:8], lines=lines, **changes)
        return _validate(tmp_path, capsys, [finding, _claim()], ACCOUNT, "--repo", repo, "--map", map_path)
    code, out, _ = check("10-15; alpha.py 30, 70-72")
    assert code == 0, out  # core/beta.py has 19 lines, core/alpha.py 72
    code, out, _ = check("10-99")
    assert code == 1 and "finding 1 (U1-1): `lines` gives line 99 of core/beta.py, which has 19 lines at" in out
    code, out, _ = check("10-15; core/nosuch.py 5; alpha.py 300")
    assert code == 1 and "`lines` names core/nosuch.py, a file the commit" in out and "does not have" in out
    assert "`lines` gives line 300 of core/alpha.py, which has 72 lines" in out
    code, out, _ = check("3-4", file="core/gone.py")
    assert code == 1 and "`file` core/gone.py is no file of the commit" in out
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8], lines="10-99")])
    assert code == 0, out  # no account: the form of `lines` only
    sweep = "| core/beta.py | load | 10 | fault SW2p1-1 |\nEND sweep=SW2 part=p1 places=1/1 findings=1\n"
    swept = _finding(id="SW2p1-1", family="SW2", commit=sha[:8], lines="10-99")
    code, out, _ = _validate(tmp_path, capsys, [swept], sweep, "--repo", repo, "--map", map_path)
    assert code == 1 and "finding 1 (SW2p1-1): `lines` gives line 99 of core/beta.py" in out
    assert out.count("PROBLEM") == 1, out
    code, out, _ = _validate(tmp_path, capsys, [_finding(id="SW2p1-1", family="SW2", lines="10-99")], sweep,
                             "--repo", repo, "--map", map_path)
    assert code == 0 and "NOTE the findings' files and lines are not checked against the commit: no such commit" \
        in out, out  # the made-up commit abcdef1 is not in the repository


def test_validate_takes_a_claim_without_a_grade(tmp_path, capsys):
    claims = [{"id": "U1-C1", "addressed_to": "x", "what": "y"},
              {"id": "U1-C2", "addressed_to": "x", "what": "y", "grade": None},
              {"id": "U1-C3", "addressed_to": "x", "what": "y", "grade": ""}]
    code, out, _ = _validate(tmp_path, capsys, [_finding(lines="12-40, 88-91; core/alpha.py 7")] + claims)
    assert code == 0, out
    graded = {"id": "U1-C1", "addressed_to": "x", "what": "y", "grade": "C"}
    code, out, _ = _validate(tmp_path, capsys, [_finding(), graded, _finding(id="U1-2", lines="about 12")])
    assert code == 1 and "a claim carries no grade" in out and "`lines` is not a line, a range or several" in out


READERS_ACCOUNT = """What I read for U1, a made-up run.

core/alpha.py: 6 of 6 (every entry of the outline, the class too)
  Scope: six entries, the class Box once.
The long ones, with what could fail in each:
  - long_one (25-72): the sum runs over a fixed range; a caller that passes
    a negative count gets the same total.
  - Box (class, 14-22): two methods and no state but its size.
core/beta.py: 3 of 3.
  Long functions: none here.

Beyond the unit, for a finding:
- gadget.py: main (5-7), the call of a made-up program.
- web/app.py first half: helper.

Not read: none in the unit; the tests by name only.

END unit=U1 files=2 functions=9/9 findings=1 claims=1
"""


def test_validate_reads_the_accounts_readers_write(tmp_path, capsys):
    """A title and headings in prose, text after a file's line, a bare `Word:` the outline lacks (prose: N7),
    function lines bulleted or not, in backticks or not, with a range that may carry the kind, lines that run on,
    a bulleted file name (`- gadget.py: ...`, not a function), `not read: none ...`."""
    assert "Long functions: none" in READERS_ACCOUNT  # a prose heading inside a file's block
    repo, map_path, sha = make_repo(tmp_path)
    findings = [_finding(commit=sha[:8]), _claim()]
    variants = [READERS_ACCOUNT,
                READERS_ACCOUNT.replace("  - long_one (25-72)", "  long_one (25-72)").replace(
                    "  - Box (class, 14-22)", "  Box (14-22, class)"),
                READERS_ACCOUNT.replace("- long_one (25-72)", "- `long_one` (lines 25-72)").replace(
                    "- Box (class, 14-22)", "* `Box`")]
    for account in variants:
        code, out, _ = _validate(tmp_path, capsys, findings, account, "--repo", repo, "--map", map_path)
        assert code == 0, (account, out)
    code, out, _ = _validate(tmp_path, capsys, findings, READERS_ACCOUNT.replace("  - long_one (25-72): the sum",
                                                                                  "  the sum"),
                             "--repo", repo, "--map", map_path)
    assert code == 1 and "long_one (48 lines): a function over 40 lines without its line" in out


def test_validate_checks_a_function_line_outside_a_files_block(tmp_path, capsys):
    """N8 of the tool's fourth review: a line in a function's form names a function wherever it stands."""
    repo, map_path, sha = make_repo(tmp_path)
    account = ACCOUNT.replace("END unit", "\n- long_one (25-72): read again\n- gone_helper (3-9): a made-up name\n\n"
                                          "END unit")
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), _claim()], account, "--repo", repo,
                             "--map", map_path)
    assert code == 1 and "the account names the function gone_helper, which the map's files of U1 lack" in out
    assert "long_one" not in out


def test_validate_still_refuses(tmp_path, capsys):
    repo, map_path, sha = make_repo(tmp_path)
    findings = [_finding(commit=sha[:8]), _claim()]
    for account, problem in (
            (ACCOUNT.replace("core/alpha.py: 6 of 6", "core/alpha.py: 7 of 6").replace("9/9", "10/9"),
             "core/alpha.py: 7 of 6 entries read"),
            (ACCOUNT.replace("functions=9/9", "functions=9"), "the closing line does not have the form of common.md"),
            (ACCOUNT.replace("END unit=U1", "END unit U1"), "the closing line does not have the form of common.md"),
            (ACCOUNT.replace("files=2", "files=3"), "the closing line says files=3, the unit U1 has 2 files")):
        code, out, _ = _validate(tmp_path, capsys, findings, account, "--repo", repo, "--map", map_path)
        assert code == 1 and problem in out, (problem, out)


LONG = "def long_one(n):\n    total = 0\n" + "".join(f"    total += {i}\n" for i in range(45)) + "    return total\n"
GAMMA = '"""Made up: a second long_one."""\n\n\n' + LONG  # long_one at 4-51
TOOL = '"""Made up: a method of the name."""\n\n\nclass Tool:\n' + "".join(
    "    " + ln + "\n" for ln in LONG.replace("long_one(n)", "long_one(self, n)").splitlines())  # Tool.long_one 5-52


def _three_files(**lines):
    """An account of U1 with core/gamma.py: per file its line and the lines given under it."""
    gamma_all = lines.get("gamma_all", 1)
    return (f"core/alpha.py: 6 of 6\n{lines.get('alpha', '')}core/beta.py: 3 of 3\n{lines.get('beta', '')}"
            f"core/gamma.py: {gamma_all} of {gamma_all}\n{lines.get('gamma', '')}{lines.get('end', '')}"
            f"END unit=U1 files=3 functions={9 + gamma_all}/{9 + gamma_all} findings=1 claims=1\n")


def test_validate_ties_a_function_line_to_its_files_entry(tmp_path, capsys):
    """A function over 40 lines has its line only when a line is that entry's: by the file block it stands under,
    by the module a qualified name gives, by its line range; a name that fits several entries covers none."""
    repo, map_path, sha = make_repo(tmp_path, {"core/gamma.py": GAMMA})
    findings = [_finding(commit=sha[:8]), _claim()]

    def check(account):
        return _validate(tmp_path, capsys, findings, account, "--repo", repo, "--map", map_path)
    # one line under alpha's file line covers alpha's long_one, not gamma's of the same name
    code, out, _ = check(_three_files(alpha="- long_one (25-72): the sum, in alpha\n"))
    assert code == 1 and "long_one (48 lines): a function over 40 lines without its line (core/gamma.py 4-51)" in out
    assert "core/alpha.py 25-72" not in out
    code, out, _ = check(_three_files(alpha="- long_one (25-72): in alpha\n", gamma="long_one: in gamma\n"))
    assert code == 0, out
    # after the last file line, a line range ties each line to its entry; a bare name could mean either
    code, out, _ = check(_three_files(end="Long ones:\n- long_one (25-72): in alpha\n- long_one (4-51): in gamma\n"))
    assert code == 0, out
    code, out, _ = check(_three_files(beta="- long_one: the sum, in both\n"))
    assert code == 1
    assert "could mean core/alpha.py long_one (25-72), core/gamma.py long_one (4-51)" in out
    assert out.count("a function over 40 lines without its line") == 2
    # a qualified name gives the file: the module's entry, or code outside the unit that covers nothing of it
    code, out, _ = check(_three_files(end="- alpha.long_one (25-72): x\n- core.gamma.long_one: y\n"))
    assert code == 0, out
    code, out, _ = check(_three_files(gamma="long_one: in gamma\n",
                                      end="Opened for a claim:\n- gadget.long_one (5-9): read for the claim\n"))
    assert code == 1 and "names the function gadget.long_one, which the map's files of U1 lack" in out
    assert "without its line (core/alpha.py 25-72)" in out
    # a method of the same short name in another file
    (tmp_path / "tool").mkdir()
    repo, map_path, sha = make_repo(tmp_path / "tool", {"core/gamma.py": TOOL})
    findings = [_finding(commit=sha[:8]), _claim()]
    code, out, _ = check(_three_files(gamma_all=2, alpha="- long_one (25-72): in alpha\n"))
    assert code == 1 and "Tool.long_one (48 lines): a function over 40 lines without its line" in out
    code, out, _ = check(_three_files(gamma_all=2, alpha="- long_one (25-72): x\n", gamma="- long_one (5-52): y\n"))
    assert code == 0, out


def test_validate_takes_deeper_lines_as_the_text_of_the_line_above(tmp_path, capsys):
    """A line indented deeper than the function line above it runs on, even in a function's form; a bullet of its
    own with its line range is a line."""
    repo, map_path, sha = make_repo(tmp_path)
    findings = [_finding(commit=sha[:8]), _claim()]
    run_on = ("core/alpha.py: 6 of 6\n- outer (7-11): calls inner once; what could fail is the\n"
              "    long_one: call below it, which is not reached from here\ncore/beta.py: 3 of 3\n"
              "END unit=U1 files=2 functions=9/9 findings=1 claims=1\n")
    code, out, _ = _validate(tmp_path, capsys, findings, run_on, "--repo", repo, "--map", map_path)
    assert code == 1 and "long_one (48 lines): a function over 40 lines without its line" in out
    nested = run_on.replace("    long_one: call below it", "  - long_one (25-72): a line of its own, nested")
    code, out, _ = _validate(tmp_path, capsys, findings, nested, "--repo", repo, "--map", map_path)
    assert code == 0, out


def test_validate_takes_a_deeper_bullet_without_its_range_as_a_detail(tmp_path, capsys):
    """A bullet indented deeper than a function's line is a detail of that line, even where it starts with a long
    function's name and a colon; only its line range after the name makes it a line of its own."""
    repo, map_path, sha = make_repo(tmp_path)
    findings = [_finding(commit=sha[:8]), _claim()]
    detail = ("core/alpha.py: 6 of 6\n- outer (7-11): calls inner\n  - long_one: is called after it\n"
              "core/beta.py: 3 of 3\nEND unit=U1 files=2 functions=9/9 findings=1 claims=1\n")
    code, out, _ = _validate(tmp_path, capsys, findings, detail, "--repo", repo, "--map", map_path)
    assert code == 1 and "long_one (48 lines): a function over 40 lines without its line (core/alpha.py 25-72)" in out
    for own in ("  - long_one (25-72): a line of its own", "  * `long_one` (lines 25-72): a line of its own"):
        code, out, _ = _validate(tmp_path, capsys, findings, detail.replace("  - long_one: is called after it", own),
                                 "--repo", repo, "--map", map_path)
        assert code == 0, (own, out)
    # the function lines a reader indents under its file's line, one under another, stay lines
    level = ("core/alpha.py: 6 of 6\n  - outer (7-11): calls inner\n    once only\n  - long_one: the sum\n"
             "core/beta.py: 3 of 3\nEND unit=U1 files=2 functions=9/9 findings=1 claims=1\n")
    code, out, _ = _validate(tmp_path, capsys, findings, level, "--repo", repo, "--map", map_path)
    assert code == 0, out


def test_validate_reads_a_wrapped_or_bulleted_not_read_list(tmp_path, capsys):
    repo, map_path, sha = make_repo(tmp_path)
    findings = [_finding(commit=sha[:8]), _claim()]
    head = "core/alpha.py: 4 of 6\nlong_one: fine\ncore/beta.py: 3 of 3\n"
    end = "END unit=U1 files=2 functions=7/9 findings=1 claims=1\n"
    for listing in ("not read: Box.grow,\n  Box.shrink\n", "not read:\n- Box.grow\n- Box.shrink\n",
                    "Not read:\n  - `Box.grow`: no caller\n  - Box.shrink\n"):
        code, out, _ = _validate(tmp_path, capsys, findings, head + listing + end, "--repo", repo, "--map", map_path)
        assert code == 0, (listing, out)
    # a list that ends: an unindented line after it is no name of it
    code, out, _ = _validate(tmp_path, capsys, findings, head + "not read: Box.grow\nBox.shrink was read\n" + end,
                             "--repo", repo, "--map", map_path)
    assert code == 1 and "core/alpha.py: 2 entries not read, the account names 1 of them" in out


def test_validate_ties_a_not_read_name_to_its_files_block(tmp_path, capsys):
    """A bare name under `not read:` excuses a function over 40 lines only of the file whose line it stands under,
    never another file's entry of that name; a name its module qualifies, that module's entry."""
    repo, map_path, sha = make_repo(tmp_path, {"core/gamma.py": GAMMA})
    findings = [_finding(commit=sha[:8]), _claim()]

    def check(account):
        return _validate(tmp_path, capsys, findings, account, "--repo", repo, "--map", map_path)
    end = "END unit=U1 files=3 functions=9/10 findings=1 claims=1\n"
    # gamma's long_one not read, alpha's left without a line: the name under gamma's line is gamma's alone
    without = "long_one (48 lines): a function over 40 lines without its line (core/alpha.py 25-72)"
    files = "core/alpha.py: 6 of 6\ncore/beta.py: 3 of 3\ncore/gamma.py: 0 of 1\n"
    code, out, _ = check(files + "not read: long_one\n" + end)
    assert code == 1 and without in out and "core/gamma.py 4-51" not in out, out
    code, out, _ = check(files + "not read: helper_of_gamma,\n  long_one is gamma's, left for later\n" + end)
    assert code == 1 and without in out, out
    code, out, _ = check("core/alpha.py: 6 of 6\n- long_one (25-72): x\ncore/beta.py: 3 of 3\ncore/gamma.py: 0 of 1\n"
                         "not read: long_one\n" + end)
    assert code == 0, out
    # a qualified name under another file's line: its module's entry
    code, out, _ = check("core/alpha.py: 6 of 6\n- long_one (25-72): x\ncore/beta.py: 3 of 3\n"
                         "not read: gamma.long_one\ncore/gamma.py: 0 of 1\n" + end)
    assert code == 0, out
    # before any file line a bare name that fits two entries excuses neither
    code, out, _ = check("not read: long_one\n" + files + end)
    assert code == 1 and "(core/alpha.py 25-72)" in out and "(core/gamma.py 4-51)" in out


def test_validate_takes_no_name_from_a_sentence_under_not_read(tmp_path, capsys):
    """The lines under `not read:` add names only while they are lists of names: a sentence that starts with a
    function's name adds none, nor does any line after the list became a sentence."""
    repo, map_path, sha = make_repo(tmp_path)
    findings = [_finding(commit=sha[:8]), _claim()]
    head = "core/alpha.py: 5 of 6\n"
    end = "core/beta.py: 3 of 3\nEND unit=U1 files=2 functions=8/9 findings=1 claims=1\n"
    for listing in ("not read: Box.grow,\n  long_one calls it, so it was read with it\n",
                    "not read: Box.grow, which only\n  long_one\n  calls\n",
                    "not read:\n- Box.grow\n- long_one calls it, read with it\n"):
        code, out, _ = _validate(tmp_path, capsys, findings, head + listing + end, "--repo", repo, "--map", map_path)
        assert code == 1, (listing, out)
        assert "long_one (48 lines): a function over 40 lines without its line (core/alpha.py 25-72)" in out
        assert "entries not read" not in out  # Box.grow is named
    # lists of names, wrapped or in bullets with their reasons, go on
    for listing in ("not read: Box.grow,\n  long_one\n", "not read:\n- `Box.grow`: no caller, none in the tests\n"
                    "- long_one (the sum): left for later\n"):
        code, out, _ = _validate(tmp_path, capsys, findings, head.replace("5 of 6", "4 of 6") + listing +
                                 end.replace("8/9", "7/9"), "--repo", repo, "--map", map_path)
        assert code == 0, (listing, out)


def test_validate_takes_only_names_from_the_not_read_lines_own_text(tmp_path, capsys):
    """The `not read:` line's own text names as the lines under it do: names alone, a reason in parentheses or after
    the first colon; from a piece that is a sentence on, nothing. `none` and `nothing` stay as they are."""
    repo, map_path, sha = make_repo(tmp_path)
    findings = [_finding(commit=sha[:8]), _claim()]
    head = "core/alpha.py: 5 of 6\n"
    end = "core/beta.py: 3 of 3\nEND unit=U1 files=2 functions=8/9 findings=1 claims=1\n"
    for text in ("Box.grow; long_one is covered above", "Box.grow, long_one calls it",
                 "Box.grow (no caller), which long_one calls, long_one", "Box.grow: called only from outer, long_one",
                 "Box.grow: no caller; long_one: left for later"):
        code, out, _ = _validate(tmp_path, capsys, findings, head + "not read: " + text + "\n" + end, "--repo", repo,
                                 "--map", map_path)
        assert code == 1, (text, out)
        assert "long_one (48 lines): a function over 40 lines without its line (core/alpha.py 25-72)" in out
        assert "entries not read" not in out  # Box.grow is named
    for text in ("Box.grow (no caller, no test), long_one", "Box.grow, long_one: both left for later, no caller",
                 "`Box.grow`, `long_one()`."):
        code, out, _ = _validate(tmp_path, capsys, findings, head.replace("5 of 6", "4 of 6") + "not read: " + text +
                                 "\n" + end.replace("8/9", "7/9"), "--repo", repo, "--map", map_path)
        assert code == 0, (text, out)
    code, out, _ = _validate(tmp_path, capsys, findings, "core/alpha.py: 6 of 6\n- long_one (25-72): x\n"
                             "not read: none; long_one is covered above\n" + end.replace("8/9", "9/9"),
                             "--repo", repo, "--map", map_path)
    assert code == 0, out


def test_validate_names_a_not_read_entry_of_a_file_whose_line_says_all_read(tmp_path, capsys):
    """A file line that says every entry read and a `not read:` name that excuses an entry of that file contradict
    each other, wherever the name stands: a name its module qualifies under another file's line too. A half's name
    of the other half's function, which its file line does not count, is no contradiction."""
    repo, map_path, sha = make_repo(tmp_path, {"core/gamma.py": GAMMA})
    findings = [_finding(commit=sha[:8]), _claim()]

    def check(account, *extra):
        return _validate(tmp_path, capsys, findings, account, "--repo", repo, "--map", map_path, *extra)
    files = "core/alpha.py: 6 of 6\ncore/beta.py: 3 of 3\ncore/gamma.py: 0 of 1\n"
    end = "END unit=U1 files=3 functions=9/10 findings=1 claims=1\n"
    code, out, _ = check(files + "not read: alpha.long_one, long_one\n" + end)
    assert code == 1, out
    assert "core/alpha.py: the file line says 6 of 6 entries read, yet `not read:` names its long_one (25-72)" in out
    assert out.count("PROBLEM") == 1, out
    code, out, _ = check("core/alpha.py: 6 of 6\n- long_one (25-72): x\nnot read: Box.grow\ncore/beta.py: 3 of 3\n"
                         "core/gamma.py: 0 of 1\nnot read: long_one\n" + end)
    assert code == 1 and "core/alpha.py: the file line says 6 of 6 entries read, yet `not read:` names its " \
        "Box.grow (18-19)" in out, out
    assert "core/gamma.py" not in out  # gamma's line says 0 of 1: its long_one not read is no contradiction
    code, out, _ = check("core/alpha.py: 6 of 6\n- long_one (25-72): x\ncore/beta.py: 3 of 3\ncore/gamma.py: 0 of 1\n"
                         "not read: long_one\n" + end)
    assert code == 0, out
    half = "web/app.py: 3 of 3\nnot read: helper (the other half's)\nEND unit=U2b files=1 functions=3/3 findings=0 " \
        "claims=0\n"
    code, out, _ = _validate(tmp_path, capsys, [], half, "--repo", repo, "--map", map_path, "--commit", sha)
    assert code == 0, out


def test_validate_names_a_file_given_two_file_lines(tmp_path, capsys):
    repo, map_path, sha = make_repo(tmp_path)
    twice = ACCOUNT.replace("core/beta.py: 3 of 3", "core/beta.py: 3 of 3\ncore/alpha.py: 6 of 6").replace(
        "functions=9/9", "functions=15/15")
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), _claim()], twice, "--repo", repo, "--map",
                             map_path)
    assert code == 1 and "core/alpha.py: 2 file lines; a file has one" in out


def test_validate_takes_a_unit_files_base_name_for_a_file(tmp_path, capsys):
    m = unit_map()
    m["units"][0]["patterns"].append("core/Dockerfile")
    repo, map_path, sha = make_repo(tmp_path, {"core/Dockerfile": "FROM scratch\n"}, the_map=m)
    account = ACCOUNT.replace("core/beta.py: 3 of 3", "core/beta.py: 3 of 3\n- Dockerfile: read whole (data)").replace(
        "files=2", "files=3")
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), _claim()], account, "--repo", repo, "--map",
                             map_path)
    assert code == 0, out
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), _claim()],
                             account.replace("- Dockerfile:", "- Makefile:"), "--repo", repo, "--map", map_path)
    assert code == 1 and "names the function Makefile" in out  # no file of the unit has that name


def test_validate_lets_a_half_name_the_other_halfs_functions(tmp_path, capsys):
    """A half's reader gives a line to a function of the other half (one whose opening part travels with its own):
    a name of the file, not one the unit lacks."""
    repo, map_path, sha = make_repo(tmp_path)
    account = ("web/app.py: 3 of 3\n- create_app (8-22): its set-up travels with this half\n- helper: not opened\n"
               "END unit=U2b files=1 functions=3/3 findings=0 claims=0\n")
    code, out, _ = _validate(tmp_path, capsys, [], account, "--repo", repo, "--map", map_path, "--commit", sha)
    assert code == 0, out
    code, out, _ = _validate(tmp_path, capsys, [], account.replace("- helper:", "- not_in_the_file:"), "--repo", repo,
                             "--map", map_path, "--commit", sha)
    assert code == 1 and "names the function not_in_the_file, which the map's files of U2b lack" in out


def test_validate_counts_a_data_file_among_the_files(tmp_path, capsys):
    m = unit_map()
    m["units"][0]["patterns"].append("core/*.pem")
    repo, map_path, sha = make_repo(tmp_path, {"core/cert.pem": "-----BEGIN MADE UP-----\n"}, the_map=m)
    account = ACCOUNT.replace("core/beta.py: 3 of 3", "core/beta.py: 3 of 3\ncore/cert.pem: read whole (data)")
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), _claim()], account.replace(
        "files=2", "files=3"), "--repo", repo, "--map", map_path)
    assert code == 0, out  # a file without outline entries needs no line of its own; files= counts it
    code, out, _ = _validate(tmp_path, capsys, [_finding(commit=sha[:8]), _claim()], account, "--repo", repo,
                             "--map", map_path)
    assert code == 1 and "the closing line says files=2, the unit U1 has 3 files" in out


SWEEP_TABLE = """file | function | line | verdict
---|---|---|---
core/beta.py | save | 5 | fine: one writer | a bar inside the why
core/beta.py | load | 10 | fault SW2p1-1
| core/alpha.py | outer | 7 | unclear: who calls it |
core/alpha.py | long_one | 30 | added; fine: no file written
added: core/alpha.py | Box.grow | 19 | fault SW2p1-2
END sweep=SW2 part=p1 places=3/3 findings=2
"""


def test_validate_reads_a_sweep_table_without_bars_and_its_added_rows(tmp_path, capsys):
    findings = [_finding(id="SW2p1-1", family="SW2"), _finding(id="SW2p1-2", family="SW2")]
    code, out, _ = _validate(tmp_path, capsys, findings, SWEEP_TABLE)
    assert code == 0, out
    assert "NOTE 2 rows marked added (sweep.md, step 4): not counted in places=3/3" in out
    code, out, _ = _validate(tmp_path, capsys, findings, SWEEP_TABLE.replace("places=3/3", "places=4/4"))
    assert code == 1
    assert "the closing line says 4 places judged, the table gives a verdict in 3 rows (and 2 rows marked added)" in out
    code, out, _ = _validate(tmp_path, capsys, findings, SWEEP_TABLE.replace("fault SW2p1-2", "fault SW2p1-9"))
    assert code == 1 and "a place says fault SW2p1-9, no finding has that id" in out


SW2P1 = [_place("core/beta.py", "save", 5), _place("core/beta.py", "load", 10), _place("core/alpha.py", "outer", 7)]


def test_validate_compares_a_sweeps_rows_with_its_places(tmp_path, capsys):
    """With --places, the given rows are the part's places by file and line: a place without a row and a row that
    is no place are named; the rows marked added are not."""
    places = tmp_path / "places.json"
    places.write_text(json.dumps({"parts": [{"id": "SW2p1", "places": SW2P1}]}), encoding="utf-8")
    twice = ("core/beta.py | save | 5 | fine: one writer\ncore/beta.py | save | 5 | fine: one writer, again\n"
             "core/beta.py | load | 10 | fine: reads only\nEND sweep=SW2 part=p1 places=3/3 findings=0\n")
    code, out, _ = _validate(tmp_path, capsys, [], twice, "--places", places)
    assert code == 1 and "PROBLEM core/alpha.py:7 (outer): a place of SW2p1 without a row in the table" in out
    assert "PROBLEM core/beta.py:5 (save): a row that is no place of SW2p1 (or a second row of one)" in out
    unmarked = twice.replace("core/beta.py | save | 5 | fine: one writer, again",
                             "core/alpha.py | Box.grow | 19 | fine: added by the agent, not marked")
    code, out, _ = _validate(tmp_path, capsys, [], unmarked, "--places", places)
    assert code == 1 and "core/alpha.py:7 (outer): a place of SW2p1 without a row" in out
    assert "core/alpha.py:19 (Box.grow): a row that is no place of SW2p1" in out
    marked = unmarked.replace("| fine: added by the agent", "| added; fine: added by the agent").replace(
        "places=3/3", "places=2/3")
    code, out, _ = _validate(tmp_path, capsys, [], marked, "--places", places)
    assert code == 0, out  # a place the closing line says was not judged: named in a note
    assert "NOTE 1 places of SW2p1 without a row, as the closing line says: core/alpha.py:7 (outer)" in out
    right = marked.replace("core/alpha.py | Box.grow | 19 | added; fine", "core/alpha.py | outer | 7 | fine").replace(
        "places=2/3", "places=3/3")
    code, out, _ = _validate(tmp_path, capsys, [], right, "--places", places)
    assert code == 0 and "without a row" not in out, out
    code, out, _ = _validate(tmp_path, capsys, [], right)
    assert code == 0, out  # without --places the rows are counted only


def test_validate_leaves_a_summary_table_out_of_the_rows(tmp_path, capsys):
    places = tmp_path / "places.json"
    places.write_text(json.dumps({"parts": [{"id": "SW2p1", "places": SW2P1}]}), encoding="utf-8")
    table = ("core/beta.py | save | 5 | fine: one writer\ncore/beta.py | load | 10 | fine: reads only\n"
             "core/alpha.py | outer | 7 | fine: no file\n\nSummary:\n| sweep | part | places | fine | unclear | fault |\n"
             "|---|---|---|---|---|---|\n| SW2 | p1 | 3 | 3 | 0 | 0 |\nEND sweep=SW2 part=p1 places=3/3 findings=0\n")
    for account in (table, table.replace("|---|---|---|---|---|---|\n", "")):
        code, out, _ = _validate(tmp_path, capsys, [], account, "--places", places)
        assert code == 0, (account, out)
    # a second table of places, under its own `file` header, goes on counting
    split = table.replace("core/alpha.py | outer | 7 | fine: no file\n",
                          "\nfile | function | line | verdict\n---|---|---|---\n| core/alpha.py | outer | 7 | fine |\n")
    code, out, _ = _validate(tmp_path, capsys, [], split, "--places", places)
    assert code == 0, out


def test_validate_counts_a_second_places_table_whatever_its_header(tmp_path, capsys):
    """A second table goes on counting the rows in a place's shape (a file first, a line third, a verdict), whatever
    its header says; a summary's rows, a verdict in them or not, still do not count."""
    places = tmp_path / "places.json"
    places.write_text(json.dumps({"parts": [{"id": "SW2p1", "places": SW2P1}]}), encoding="utf-8")
    first = ("file | function | line | verdict\n---|---|---|---\ncore/beta.py | save | 5 | fine: one writer\n"
             "core/beta.py | load | 10 | fine: reads only\n\n")
    end = "END sweep=SW2 part=p1 places=3/3 findings=0\n"
    for header in ("| Place | function | line | verdict |", "| where | what | at | judged |"):
        split = first + header + "\n|---|---|---|---|\n| core/alpha.py | outer | 7 | fine: no file |\n" + end
        code, out, _ = _validate(tmp_path, capsys, [], split, "--places", places)
        assert code == 0, (header, out)
    summary = (first.replace("\n\n", "\ncore/alpha.py | outer | 7 | fine: no file\n\n") +
               "| sweep | part | places | verdicts |\n|---|---|---|---|\n| SW2 | p1 | 3 | fine: 3 of 3 |\n" + end)
    code, out, _ = _validate(tmp_path, capsys, [], summary, "--places", places)
    assert code == 0, out


def test_validate_counts_a_root_file_in_a_second_places_table(tmp_path, capsys):
    """A root file without a slash and a suffix (a made-up `Taskfile`) in a second table's first cell is a place's
    row where it is a file of the part's places (--places), or where its table has the places' own header; a
    summary's row whose first cell is a word still counts nothing, with --places or without."""
    places = tmp_path / "places.json"
    places.write_text(json.dumps({"parts": [{"id": "SW2p1", "places": [
        _place("core/beta.py", "save", 5), _place("Taskfile", None, 3)]}]}), encoding="utf-8")
    first = "file | function | line | verdict\n---|---|---|---\ncore/beta.py | save | 5 | fine: one writer\n\n"
    end = "END sweep=SW2 part=p1 places=2/2 findings=0\n"
    row = "\n|---|---|---|---|\n| Taskfile | - | 3 | fine: one task |\n"
    for header in ("| file | function | line | verdict |", "| where | what | at | judged |"):
        code, out, _ = _validate(tmp_path, capsys, [], first + header + row + end, "--places", places)
        assert code == 0, (header, out)
    code, out, _ = _validate(tmp_path, capsys, [], first + "| File | Function | Line | Verdict |" + row + end)
    assert code == 0, out  # without --places: the places' own header
    code, out, _ = _validate(tmp_path, capsys, [], first + "| where | what | at | judged |" + row + end)
    assert code == 1 and "the closing line says 2 places judged, the table gives a verdict in 1 rows" in out
    summary = (first.replace("\n\n", "\nTaskfile | - | 3 | fine: one task\n\n") +
               "| sweep | part | places | verdicts |\n|---|---|---|---|\n| SW2 | p1 | 2 | fine: 2 of 2 |\n" + end)
    for extra in ((), ("--places", places)):
        code, out, _ = _validate(tmp_path, capsys, [], summary, *extra)
        assert code == 0, (extra, out)


def _form_examples():
    """The two example blocks of common.md's "The form, exactly", as they stand."""
    with open(os.path.join(REPO, "docs", "code-review", "instructions", "common.md"), encoding="utf-8") as f:
        text = f.read()
    blocks, inside = [], None
    for line in text.split("**The form, exactly**", 1)[1].splitlines():
        if line.strip() == "```":
            if inside is None:
                inside = []
            else:
                blocks.append(textwrap.dedent("\n".join(inside)) + "\n")
                inside = None
                if len(blocks) == 2:
                    break
        elif inside is not None:
            inside.append(line)
    return blocks


def _shop_tree():
    """shop/cart.py with twelve entries (eight small functions, add_item at 40-95, the class Cart with size and
    total at 120-171) and shop/tax.py with seven (load_rates holding line 18, _old_rates); unit U9."""
    cart = ['"""A made-up cart."""', ""]
    for i in range(1, 9):
        cart += [f"def step{i}(cart):", f"    return cart + {i}", ""]
    cart += [""] * (39 - len(cart))
    cart += ["def add_item(cart, item):"] + ["    cart = cart + [item]"] * 54 + ["    return cart"]
    cart += [""] * (99 - len(cart))
    cart += ["class Cart:", "    def size(self):", "        return 0"]
    cart += [""] * (119 - len(cart))
    cart += ["    def total(self):"] + ["        t = 0"] * 50 + ["        return t"]
    tax = ['"""Made-up rates."""', "", "RATE = 2", ""]
    for name in ("rate_of", "round_tax", "apply_tax", "tax_free"):
        tax += [f"def {name}(x):", "    return x * RATE", ""]
    tax += ["def load_rates(path):", "    rows = []", "    return rows", "", "def _old_rates():", "    return {}", "",
            "def summary():", "    return 0"]
    m = unit_map()
    m["units"].append({"id": "U9", "name": "Shop", "area": "shop", "read": "tier 2", "order": 9, "effort": "medium",
                       "rules": [], "code_map": "core.md", "tests": [], "patterns": ["shop/*.py"]})
    return {"shop/cart.py": "\n".join(cart) + "\n", "shop/tax.py": "\n".join(tax) + "\n"}, m


def test_the_examples_of_common_md_pass(tmp_path, capsys):
    """The pair of spec.md, section 6: the account's form in common.md and `validate`. The two examples of "The
    form, exactly" pass as they stand, against a made-up tree built to fit them."""
    unit_text, sweep_text = _form_examples()
    assert unit_text.startswith("shop/cart.py: 12 of 12") and "END unit=U9" in unit_text
    assert "END sweep=SW99 part=p1" in sweep_text
    files, m = _shop_tree()
    repo, map_path, sha = make_repo(tmp_path, files, the_map=m)
    fns = {f.name: f for f in rc.python_outline(files["shop/cart.py"])[0]}
    assert (fns["add_item"].start, fns["add_item"].end, fns["Cart.total"].start, fns["Cart.total"].end) == \
        (40, 95, 120, 171) and len(fns) == 12
    found = [_finding(id=f"U9-{n}", commit=sha[:8], file="shop/cart.py", symbol="add_item") for n in (1, 2, 3)]
    claim = {"id": "U9-C1", "addressed_to": "shop/tax.py load_rates", "what": "the rates come back whole"}
    code, out, _ = _validate(tmp_path, capsys, found + [claim], unit_text, "--repo", repo, "--map", map_path)
    assert code == 0, out
    places = tmp_path / "places.json"
    places.write_text(json.dumps({"parts": [{"id": "SW99p1", "places": [
        {"file": "shop/cart.py", "function": "add_item", "line": 52},
        {"file": "shop/cart.py", "function": "Cart.save", "line": 180},  # the rows are compared with the places
        {"file": "shop/tax.py", "function": "load_rates", "line": 18}]}]}), encoding="utf-8")
    code, out, _ = _validate(tmp_path, capsys, [_finding(id="SW99p1-1", family="SW2")], sweep_text,
                             "--places", places)
    assert code == 0, out
