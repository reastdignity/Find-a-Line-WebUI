"""tools/review_units.py `places` and `packet` (tools/review_places.py) on made-up git repositories, and the pair
of docs/code-review/spec.md, section 6: the sweeps' ids in sweeps.md and the tool's signatures."""

import json
import os

import pytest

from test_review_units_tree import REPO, make_repo, run, unit_map

import review_places as rp

SWEEPS = """# Made-up sweeps

### SW1: a rule repeated in two places
- **Runs:** 2, by rule file (core-rule; other-rule
  and more).

### SW2: state files written in place
- **Runs:** 1.

### SW3: a failure kept for months
- **Runs:** 1.

### SW6: error paths
- **Runs:** 2.

### FL12: layout
- **Runs:** 3: the measurement, then two agents.
"""

MANY = "\n\n".join(f"def w{i}(p, d):\n    with open(p, 'w') as f:\n        f.write(d)" for i in range(6)) + "\n"


def _repo(tmp_path, files=None):
    repo, map_path, sha = make_repo(tmp_path, files)
    sweeps = tmp_path / "sweeps.md"
    sweeps.write_text(SWEEPS, encoding="utf-8")
    return repo, map_path, str(sweeps), sha


def test_the_sweeps_ids_of_sweeps_md_are_the_tools():
    """The pair of section 6: a sweep added to or removed from sweeps.md needs its signature, chain or measuring
    here, and the reverse."""
    catalogue = rp.sweeps_catalogue(os.path.join(REPO, "docs", "code-review", "sweeps.md"))
    tool = set(rp.SIGNATURES) | set(rp.CHAIN_SWEEPS) | set(rp.MEASURED_SWEEPS)
    assert set(catalogue) == tool
    assert len(catalogue) == 25 and all(entry["runs"] >= 1 for entry in catalogue.values())


def test_a_signature_finds_its_places(tmp_path, capsys):
    repo, map_path, sweeps, sha = _repo(tmp_path)
    out = tmp_path / "out"
    code, text, _ = run(capsys, "places", "SW2", "--repo", repo, "--map", map_path, "--sweeps", sweeps, "--out", out)
    assert code == 0, text
    data = json.loads((out / "SW2.json").read_text(encoding="utf-8"))
    rows = [(p["file"], p["function"], p["kind"]) for part in data["parts"] for p in part["places"]]
    assert rows == [("core/beta.py", "save", "write_open")]  # json.dump(data, f) is that open's write
    beta = (repo / "core" / "beta.py").read_text(encoding="utf-8").splitlines()
    assert data["parts"][0]["places"][0]["line"] == next(i for i, ln in enumerate(beta, 1) if 'open(path, "w")' in ln)
    assert data["commit"] == sha and "| core/beta.py | save |" in text
    code, text, _ = run(capsys, "places", "SW6", "--repo", repo, "--map", map_path, "--sweeps", sweeps)
    assert code == 0 and "| core/beta.py | load |" in text and "except Exception" in text


WRITERS = '''\
import shutil
import tempfile
from pathlib import Path

import numpy as np


def writers(path, mode, data, image):
    grid = np.lib.format.open_memmap(path, mode="w+", dtype="f4", shape=(2, 2))
    data.tofile(path)
    with tempfile.NamedTemporaryFile(dir=path, delete=False) as f:
        f.write(b"x")
    fd, name = tempfile.mkstemp()
    with open(path, mode) as f:
        f.write("y")
    Path(path).open("w").close()
    shutil.copy2(path, path + ".bak")
    image.open(path)
    with tempfile.NamedTemporaryFile("r") as reader:
        reader.read()
    return grid


def one_file(path, data, table):
    with open(path, "wb") as f:
        data.tofile(f)
        np.save(f, data)
    scratch = tempfile.TemporaryFile()
    table.tofile(path)
    return scratch


def rebound(path, data, store):
    with open(path, "w") as f:
        f.write("x")
    with store.writer(path + ".json") as f:
        np.save(f, data)
'''


def test_sw2_sees_every_kind_of_write(tmp_path, capsys):
    repo, map_path, sweeps, _ = _repo(tmp_path, {"core/writers.py": WRITERS})
    out = tmp_path / "out"
    code, text, _ = run(capsys, "places", "SW2", "--repo", repo, "--map", map_path, "--sweeps", sweeps, "--out", out)
    assert code == 0, text
    data = json.loads((out / "SW2.json").read_text(encoding="utf-8"))
    kinds = [p["kind"] for part in data["parts"] for p in part["places"] if p["file"] == "core/writers.py"]
    assert kinds == ["write_open", "array_write", "temp_file", "temp_file", "write_open", "write_open", "copy",
                     "write_open", "array_write",  # one_file: its open once, and the tofile of a path
                     "write_open", "dump"]  # rebound
    assert "a mode set at run time" in text and "not seen:" in data["search"] and "SQLite" in data["search"]
    one = [p for part in data["parts"] for p in part["places"] if p.get("function") == "one_file"]
    assert [p["kind"] for p in one] == ["write_open", "array_write"]  # no TemporaryFile, no write into f
    assert "an anonymous tempfile.TemporaryFile is left out" in data["search"]
    # a name bound again to a writer the search does not know: the write through it is a place of its own
    assert [p["kind"] for part in data["parts"] for p in part["places"] if p.get("function") == "rebound"] == \
        ["write_open", "dump"]


def test_places_are_grouped_into_parts(tmp_path, capsys):
    repo, map_path, sweeps, _ = _repo(tmp_path, {"core/gamma.py": MANY, "core/delta.py": MANY})
    out = tmp_path / "out"
    code, text, _ = run(capsys, "places", "SW2", "--repo", repo, "--map", map_path, "--sweeps", sweeps, "--out", out,
                        "--parts", "3")
    assert code == 0, text
    data = json.loads((out / "SW2.json").read_text(encoding="utf-8"))
    assert data["places"] == 13 and [p["id"] for p in data["parts"]] == ["SW2p1", "SW2p2", "SW2p3"]
    sizes = [len(p["places"]) for p in data["parts"]]
    assert sum(sizes) == 13 and max(sizes) - min(sizes) <= 6
    assert {p["file"] for p in data["parts"][0]["places"]} == {"core/beta.py", "core/delta.py"}  # cut at a file
    code, text, _ = run(capsys, "places", "SW2", "--repo", repo, "--map", map_path, "--sweeps", sweeps,
                        "--per-run", "5", "--out", out)
    data = json.loads((out / "SW2.json").read_text(encoding="utf-8"))
    assert len(data["parts"]) == 3
    code, text, _ = run(capsys, "places", "SW6", "--repo", repo, "--map", map_path, "--sweeps", sweeps,
                        "--out", out)  # the default: the sweep's Runs (2), here one place
    data = json.loads((out / "SW6.json").read_text(encoding="utf-8"))
    assert [len(p["places"]) for p in data["parts"]] == [1]


def test_sw1_parts_follow_the_rule_groups_of_its_runs(tmp_path, capsys):
    other = '---\npaths:\n  - "web/**"\n---\n## Must stay in sync\n\n- `web/app.py` and `core/alpha.py`.\n'
    repo, map_path, sweeps, _ = _repo(tmp_path, {".claude/rules/other-rule.md": other})
    out = tmp_path / "out"
    code, text, _ = run(capsys, "places", "SW1", "--repo", repo, "--map", map_path, "--sweeps", sweeps, "--out", out)
    assert code == 0, text
    data = json.loads((out / "SW1.json").read_text(encoding="utf-8"))
    assert [[p["rule"] for p in part["places"]] for part in data["parts"]] == [["core-rule", "core-rule"],
                                                                              ["other-rule"]]


def test_a_chain_and_a_measured_sweep(tmp_path, capsys):
    repo, map_path, sweeps, _ = _repo(tmp_path)
    code, text, _ = run(capsys, "places", "SW3", "--repo", repo, "--map", map_path, "--sweeps", sweeps)
    assert code == 0 and "give the coordinator's chain with --chain FILE" in text
    chain = tmp_path / "chain.md"
    chain.write_text("| core/beta.py | load | |\n| core/alpha.py | outer | 7 |\n", encoding="utf-8")
    code, text, _ = run(capsys, "places", "SW3", "--repo", repo, "--map", map_path, "--sweeps", sweeps,
                        "--chain", chain)
    assert code == 0 and "| core/beta.py | load | 10 |" in text and "| core/alpha.py | outer | 7 |" in text
    code, text, _ = run(capsys, "places", "FL12", "--repo", repo, "--map", map_path, "--sweeps", sweeps)
    assert code == 0 and "0 places" in text and "its places come from measuring the pages" in text


def test_a_chain_in_json_and_its_files(tmp_path, capsys):
    repo, map_path, sweeps, _ = _repo(tmp_path, {"Dockerfile": "FROM scratch\n"})
    chain = tmp_path / "chain.json"
    chain.write_text(json.dumps({"places": [{"file": "core/beta.py", "function": "load"},
                                            ["core/alpha.py", "outer", 7]]}), encoding="utf-8")
    code, text, _ = run(capsys, "places", "SW3", "--repo", repo, "--map", map_path, "--sweeps", sweeps,
                        "--chain", chain)
    assert code == 0 and "| core/beta.py | load | 10 |" in text and "| core/alpha.py | outer | 7 |" in text, text
    table = tmp_path / "chain.md"
    table.write_text("| file | function | line |\n|---|---|---|\n| Dockerfile | | 1 |\n| core/nowhere.py | gone | 5 |\n",
                     encoding="utf-8")
    code, text, _ = run(capsys, "places", "SW3", "--repo", repo, "--map", map_path, "--sweeps", sweeps,
                        "--chain", table)
    assert code == 0 and "| Dockerfile |" in text and "nowhere" not in text.split("## ")[-1]
    assert "the chain names 1 files the commit lacks, left out: core/nowhere.py" in text
    chain.write_text(json.dumps({"steps": []}), encoding="utf-8")
    code, _, err = run(capsys, "places", "SW3", "--repo", repo, "--map", map_path, "--sweeps", sweeps,
                       "--chain", chain)
    assert code == 2 and "holds no list of places" in err


def test_parts_drop_no_place():
    for n in (1, 2, 7, 30, 101):
        places = [{"file": f"f{i % 4}.py", "line": i} for i in range(n)]
        for k in (1, 2, 3, 5, 40):
            parts = rp.group(list(places), k)
            got = [(p["file"], p["line"]) for part in parts for p in part]
            assert sorted(got) == sorted((p["file"], p["line"]) for p in places) and len(parts) == min(k, n)


def test_the_closest_notes_of_sw10_and_fl8():
    assert "memory budget" in rp.SIGNATURES["SW10"]["closest"]
    assert "API layer" in rp.SIGNATURES["FL8"]["closest"]


def test_calls_tables_say_when_they_are_cut(tmp_path):
    import shutil
    if shutil.which("node") is None:  # rc.outlines can start Node for viewer files (tests/test_node_gate.py)
        pytest.skip("needs Node: the outline can start it for the viewer's files")
    import review_common as rc
    repo, _, _, sha = _repo(tmp_path)
    git = rc.Git(str(repo))
    files = git.files(sha)
    outlines, _ = rc.outlines(git, sha, files)
    text = "\n".join(rp.calls_lines(git, sha, ["core/alpha.py"], files, outlines, limit=0))
    assert "... and 2 more" in text  # core/beta.py's use and the made-up test call outer
    text = "\n".join(rp.calls_lines(git, sha, ["core/beta.py"], files, outlines, limit=0))
    assert "... and 1 more" in text  # beta calls alpha.outer


def test_packet_writes_its_files(tmp_path, capsys):
    repo, map_path, sweeps, sha = _repo(tmp_path)
    private = tmp_path / "private"
    (private / "digest").mkdir(parents=True)
    (private / "digest" / "core.md").write_text("D-core-1 core/beta.py: a made-up decision\n", encoding="utf-8")
    (private / "leads").mkdir()
    (private / "leads" / "U1.json").write_text(json.dumps([
        {"file": "core/beta.py", "line": 12, "tool": "ruff", "rule": "BLE001", "text": "broad except"},
        {"file": "web/app.py", "line": 3, "tool": "ruff", "rule": "X", "text": "not this unit's"}]), encoding="utf-8")
    code, text, _ = run(capsys, "packet", "U1", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 0, text
    folder = private / "packets" / "U1"
    assert sorted(os.listdir(folder)) == ["calls.md", "candidates.json", "digest.md", "job.md", "leads.json",
                                          "outline.md", "pairs.md", "tests.md", "verdicts.md"]
    assert "core/alpha.py: lines 1-" in (folder / "job.md").read_text(encoding="utf-8")
    assert "a made-up decision" in (folder / "digest.md").read_text(encoding="utf-8")
    assert [lead["rule"] for lead in json.loads((folder / "leads.json").read_text())["leads"]] == ["BLE001"]
    outline = (folder / "outline.md").read_text(encoding="utf-8")
    assert "`outer.inner`" in outline and "`Box.grow`" in outline
    assert "tests/test_alpha.py" in (folder / "tests.md").read_text(encoding="utf-8")
    assert "core-rule.md:" in (folder / "pairs.md").read_text(encoding="utf-8")
    assert "does not exist" in json.loads((folder / "candidates.json").read_text())["note"]
    assert "(none:" in (folder / "verdicts.md").read_text(encoding="utf-8")


def test_packet_of_a_half_and_of_a_sweeps_part(tmp_path, capsys):
    repo, map_path, sweeps, _ = _repo(tmp_path)
    private = tmp_path / "private"
    code, text, _ = run(capsys, "packet", "U2b", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 0, text
    job = (private / "packets" / "U2b" / "job.md").read_text(encoding="utf-8")
    assert "web/app.py: lines 18-" in job and "Your half: U2b, from the route /api/second" in job
    outline = (private / "packets" / "U2b" / "outline.md").read_text(encoding="utf-8")
    assert "`create_app.first` (other half)" in outline and "`Hub.send`:" in outline
    assert "No digest for the area web" in (private / "packets" / "U2b" / "digest.md").read_text(encoding="utf-8")
    code, text, _ = run(capsys, "packet", "SW2p1", "--private", private, "--repo", repo, "--map", map_path,
                        "--sweeps", sweeps)
    assert code == 0, text
    folder = private / "packets" / "SW2p1"
    assert sorted(os.listdir(folder)) == ["calls.md", "candidates.json", "digest.md", "job.md", "leads.json",
                                          "outline.md", "pairs.md", "places.md", "tests.md", "verdicts.md"]
    assert "`save`" in (folder / "outline.md").read_text(encoding="utf-8")
    assert "| core/beta.py | save |" in (folder / "places.md").read_text(encoding="utf-8")
    code, _, err = run(capsys, "packet", "SW2p9", "--private", private, "--repo", repo, "--map", map_path,
                       "--sweeps", sweeps)
    assert code == 2 and "has no part SW2p9" in err


def test_the_packets_count_is_the_one_validate_takes(tmp_path, capsys):
    """job.md and outline.md give per file the `<all>` of the account (one definition, review_common's
    counted_entries), and an account that copies them passes validate: a whole unit and a half."""
    import re
    repo, map_path, sweeps, sha = _repo(tmp_path)
    private = tmp_path / "private"
    for uid, lines in (("U1", "long_one: the sum of a fixed range\n"), ("U2b", ""), ("U2a", "")):
        code, text, _ = run(capsys, "packet", uid, "--private", private, "--repo", repo, "--map", map_path)
        assert code == 0, text
        job = (private / "packets" / uid / "job.md").read_text(encoding="utf-8")
        counts = re.findall(r"^- (\S+): lines \d+-\d+; entries to count: (\d+)$", job, re.M)
        n_files = int(re.search(r"^Files: (\d+) \(your closing line's files=\1\)", job, re.M).group(1))
        outline = (private / "packets" / uid / "outline.md").read_text(encoding="utf-8")
        assert counts and all(f"Entries to count: {n} " in outline for _, n in counts), outline
        total = sum(int(n) for _, n in counts)
        account = "".join(f"{p}: {n} of {n}\n" for p, n in counts) + lines + \
            f"END unit={uid} files={n_files} functions={total}/{total} findings=0 claims=0\n"
        (tmp_path / "findings.json").write_text("[]", encoding="utf-8")
        (tmp_path / "account.md").write_text(account, encoding="utf-8")
        code, out, _ = run(capsys, "validate", tmp_path / "findings.json", "--account", tmp_path / "account.md",
                           "--repo", repo, "--map", map_path, "--commit", sha)
        assert code == 0, (uid, account, out)
    assert counts == [("web/app.py", "4")]  # U2a: helper, create_app and its nested guard and first; U2b has 3


def test_packet_refuses_a_tracked_tree(tmp_path, capsys):
    repo, map_path, sweeps, _ = _repo(tmp_path)
    code, _, err = run(capsys, "packet", "U1", "--private", repo / "docs", "--repo", repo, "--map", map_path)
    assert code == 2 and "refused" in err and not (repo / "docs" / "packets").exists()
    assert unit_map()["units"][1]["parts"]  # the made-up map's half, used above
