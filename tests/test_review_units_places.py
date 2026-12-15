"""tools/review_units.py `places` and `packet` (tools/review_places.py) on made-up git repositories, and the pair
of docs/code-review/spec.md, section 6: the sweeps' ids in sweeps.md and the tool's signatures."""

import json
import os
import re

import pytest

from test_review_units_tree import REPO, make_repo, run, unit_map

import review_common as rc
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
    # BLE001 is not of the tools that stay in packets (spec.md, item 38): left out, --all-leads gives it
    assert json.loads((folder / "leads.json").read_text())["leads"] == []
    run(capsys, "packet", "U1", "--private", private, "--repo", repo, "--map", map_path, "--all-leads")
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
    assert "digest-more.md" not in (folder / "digest.md").read_text(encoding="utf-8")  # no digest file, no pointer
    assert "(no digest file of the areas)" in text
    code, _, err = run(capsys, "packet", "SW2p9", "--private", private, "--repo", repo, "--map", map_path,
                       "--sweeps", sweeps)
    assert code == 2 and "has no part SW2p9" in err


LEADS = [{"file": "core/beta.py", "line": 6, "tool": "ruff", "rule": "C901", "text": "save is complex"},
         {"file": "core/beta.py", "line": 6, "tool": "ruff", "rule": "BLE001", "text": "not on the short list"},
         {"file": "core/beta.py", "line": 11, "tool": "ruff", "rule": "PLR0913", "text": "load: not a place"},
         {"file": "core/beta.py", "line": 18, "tool": "jscpd", "rule": "", "text": "a copy"},
         {"file": "core/alpha.py", "line": 30, "tool": "vulture", "rule": "", "text": "unused, stage 3 only"},
         {"file": "core/alpha.py", "line": 9, "tool": "ruff", "rule": "F811", "text": "redefined"}]

DIGEST = """# Made-up digest of the area core
Known and decided items, all made up.

K-core-1 [core] core/beta.py save: a made-up known fault
D-core-2 [core] beta.save writes its file in place, decided
D-core-3 [core] core.beta.load reads what save wrote
  and a line that runs on
D-core-4 [core] one_file keeps its handle open
D-core-5 [core] beta.md says nothing of the code
D-core-6 [core] save and main alone name nothing
D-core-7 [core] alpha.outer is decided
X-core-8 [core] writers.py by its base name
"""


def test_packet_carries_the_short_list_of_leads_and_the_second_digest(tmp_path, capsys):
    repo, map_path, sweeps, sha = _repo(tmp_path)
    private = tmp_path / "private"
    (private / "digest").mkdir(parents=True)
    (private / "digest" / "core.md").write_text("D-core-1 core/beta.py: the capped items\n", encoding="utf-8")
    (private / "digest" / "core-more.md").write_text("D-core-9 core/beta.py: the overflow\n", encoding="utf-8")
    (private / "leads").mkdir()
    (private / "leads" / "U1.json").write_text(json.dumps(LEADS), encoding="utf-8")
    code, text, _ = run(capsys, "packet", "U1", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 0, text
    folder = private / "packets" / "U1"
    assert "the capped items" in (folder / "digest.md").read_text(encoding="utf-8")
    assert "the overflow" in (folder / "digest-more.md").read_text(encoding="utf-8")
    leads = json.loads((folder / "leads.json").read_text(encoding="utf-8"))
    assert [(x["tool"], x["rule"]) for x in leads["leads"]] == [("ruff", "C901"), ("ruff", "PLR0913"), ("jscpd", ""),
                                                                ("ruff", "F811")]
    assert "4 of 6 leads" in leads["notes"][-1]
    code, text, _ = run(capsys, "packet", "U1", "--private", private, "--repo", repo, "--map", map_path,
                        "--all-leads")
    assert len(json.loads((folder / "leads.json").read_text(encoding="utf-8"))["leads"]) == 6
    (private / "digest" / "core-more.md").unlink()
    run(capsys, "packet", "U1", "--private", private, "--repo", repo, "--map", map_path)
    assert not (folder / "digest-more.md").exists()  # no second file (the earlier one removed), and no note of it
    assert "-more" not in (folder / "digest.md").read_text(encoding="utf-8")


def test_a_sweep_parts_packet_carries_what_concerns_its_places(tmp_path, capsys):
    repo, map_path, sweeps, sha = _repo(tmp_path, {"core/writers.py": WRITERS})
    private = tmp_path / "private"
    (private / "digest").mkdir(parents=True)
    (private / "digest" / "core.md").write_text(DIGEST, encoding="utf-8")
    (private / "digest" / "core-more.md").write_text("D-core-10 [core] rebound is not a word here\n"
                                                    "D-core-11 [core] writers.rebound in the overflow\n",
                                                    encoding="utf-8")
    (private / "leads").mkdir()
    (private / "leads" / "U1.json").write_text(json.dumps(LEADS), encoding="utf-8")
    code, text, _ = run(capsys, "packet", "SW2p1", "--private", private, "--repo", repo, "--map", map_path,
                        "--sweeps", sweeps)
    assert code == 0, text
    folder = private / "packets" / "SW2p1"
    digest = (folder / "digest.md").read_text(encoding="utf-8")
    kept = sorted(set(re.findall(r"^[KDX]-core-\d+", digest, re.M)))
    assert kept == ["D-core-11", "D-core-2", "D-core-3", "D-core-4", "K-core-1", "X-core-8"], digest
    assert "and a line that runs on" in digest  # an item's indented lines go with it
    assert "5 of 8 items" in digest and "1 of 2 items" in digest
    assert "digest items kept: 6 of 10" in text
    leads = json.loads((folder / "leads.json").read_text(encoding="utf-8"))
    assert [(x["rule"], x["line"]) for x in leads["leads"]] == [("C901", 6)]  # in save; load and alpha hold no place
    # the items that name none of the places ride along to search (the user, 2026-12-15: "Carry the rest to search")
    more = (folder / "digest-more.md").read_text(encoding="utf-8")
    assert sorted(set(re.findall(r"^[KDX]-core-\d+", more, re.M))) == ["D-core-10", "D-core-5", "D-core-6",
                                                                       "D-core-7"]


MORE = "D-core-10 [core] rebound is not a word here\nD-core-11 [core] writers.rebound in the overflow\n"
MORE_FIRST_LINE = "# The digest's other items of your areas: search them before you call something a fault"


def packet_items(text):
    """The items of a packet's digest.md or digest-more.md: its own comment lines (a source file's path and counts)
    left out, which would otherwise run on after the item above them."""
    return rp.digest_items("\n".join(ln for ln in text.splitlines() if not ln.startswith("<!-- ")))[1]


def _sweep_part_tree(tmp_path):
    repo, map_path, sweeps, sha = _repo(tmp_path, {"core/writers.py": WRITERS})
    private = tmp_path / "private"
    (private / "digest").mkdir(parents=True)
    (private / "digest" / "core.md").write_text(DIGEST, encoding="utf-8")
    (private / "digest" / "core-more.md").write_text(MORE, encoding="utf-8")
    return repo, map_path, sweeps, private


def test_a_sweep_parts_second_digest_file_holds_every_other_item_once(tmp_path, capsys):
    """By default a sweep part's digest.md holds the items that name its places, digest-more.md every other item of
    its areas' two files, under a first line that says what it is: together each item once, none lost."""
    from collections import Counter
    repo, map_path, sweeps, private = _sweep_part_tree(tmp_path)
    code, text, _ = run(capsys, "packet", "SW2p1", "--private", private, "--repo", repo, "--map", map_path,
                        "--sweeps", sweeps)
    assert code == 0, text
    folder = private / "packets" / "SW2p1"
    digest = (folder / "digest.md").read_text(encoding="utf-8")
    more = (folder / "digest-more.md").read_text(encoding="utf-8")
    assert more.splitlines()[0] == MORE_FIRST_LINE
    assert "are in digest-more.md: search it before you call something a fault" in digest
    first, second = packet_items(digest), packet_items(more)
    assert any(i.startswith("K-core-1 ") for i in first) and not any(i.startswith("K-core-1 ") for i in second)
    assert any(i.startswith("D-core-7 ") for i in second) and not any(i.startswith("D-core-7 ") for i in first)
    assert Counter(first + second) == Counter(rp.digest_items(DIGEST)[1] + rp.digest_items(MORE)[1])
    assert len(first + second) == 10 and "  and a line that runs on" in "\n".join(first)
    assert "digest items kept: 6 of 10, the other 4 in digest-more.md" in text
    assert "3 of 8 items, naming none of your places" in more and "1 of 2 items, naming none" in more


def test_digest_matched_only_leaves_the_other_items_out(tmp_path, capsys):
    """`--digest-matched-only` gives the old behaviour, for a check: the matched items only, no digest-more.md (an
    earlier packet's removed); a unit's packet keeps its area's second file with it too."""
    repo, map_path, sweeps, private = _sweep_part_tree(tmp_path)
    run(capsys, "packet", "SW2p1", "--private", private, "--repo", repo, "--map", map_path, "--sweeps", sweeps)
    folder = private / "packets" / "SW2p1"
    matched = packet_items((folder / "digest.md").read_text(encoding="utf-8"))
    assert (folder / "digest-more.md").exists()
    code, text, _ = run(capsys, "packet", "SW2p1", "--private", private, "--repo", repo, "--map", map_path,
                        "--sweeps", sweeps, "--digest-matched-only")
    assert code == 0, text
    assert not (folder / "digest-more.md").exists()
    digest = (folder / "digest.md").read_text(encoding="utf-8")
    assert packet_items(digest) == matched and "The other items of your areas are not in this packet." in digest
    assert "digest items kept: 6 of 10, the other 4 left out (--digest-matched-only)" in text
    code, text, _ = run(capsys, "packet", "U1", "--private", private, "--repo", repo, "--map", map_path,
                        "--digest-matched-only")
    assert code == 0 and (private / "packets" / "U1" / "digest-more.md").read_text(encoding="utf-8").endswith(
        MORE + "\n"), text


def test_a_units_packet_keeps_its_areas_two_files_as_they_are(tmp_path, capsys):
    """A unit's packet does not change: digest.md is its area's <area>.md, digest-more.md its <area>-more.md, each
    under one comment line with its path; no first line of a sweep's part; its files' leads, not its places'."""
    repo, map_path, sweeps, private = _sweep_part_tree(tmp_path)
    (private / "leads").mkdir()
    (private / "leads" / "U1.json").write_text(json.dumps(LEADS), encoding="utf-8")
    code, text, _ = run(capsys, "packet", "U1", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 0, text
    folder = private / "packets" / "U1"
    for name, source in (("digest.md", DIGEST), ("digest-more.md", MORE)):
        got = (folder / name).read_text(encoding="utf-8")
        stem = name.replace("digest", "core")
        assert re.fullmatch(r"<!-- [^\n]*" + re.escape(stem) + r" -->\n" + re.escape(source) + r"\n", got), got
    leads = json.loads((folder / "leads.json").read_text(encoding="utf-8"))["leads"]
    assert [(x["rule"], x["line"]) for x in leads] == [("C901", 6), ("PLR0913", 11), ("", 18), ("F811", 9)]
    assert "digest items kept" not in text


def test_a_line_neither_indented_nor_an_item_goes_with_the_item_above():
    """A continuation left unindented and a heading between items belong to the item above them; only the head
    before the first item and blank lines are not in an item."""
    head, items = rp.digest_items("# head\n\nK-x-1 [x] first\nlazy words of the first\n## A heading between items\n"
                                  "D-x-2 [x] two\n\n  indented after a blank\n")
    assert head == ["# head", ""]
    assert items == ["K-x-1 [x] first\nlazy words of the first\n## A heading between items",
                     "D-x-2 [x] two\n  indented after a blank"]


def test_an_indented_line_shaped_like_an_id_runs_on():
    """A line that begins with an id is a new item only where it is indented no more than the item above."""
    assert rp.digest_items("D-x-5 [x] five\n  - D-x-6 [x] six, said the same\n")[1] == [
        "D-x-5 [x] five\n  - D-x-6 [x] six, said the same"]
    assert rp.digest_items("- K-x-1 [x] a\n  - K-x-2 [x] under a\n- `K-x-3` [x] c\n")[1] == [
        "- K-x-1 [x] a\n  - K-x-2 [x] under a", "- `K-x-3` [x] c"]
    assert rp.digest_items("  - K-x-1 [x] a\n  - K-x-2 [x] b\nK-x-3 [x] c\n")[1] == [  # a list indented as a whole
        "  - K-x-1 [x] a", "  - K-x-2 [x] b", "K-x-3 [x] c"]


def test_a_byte_order_mark_loses_no_item():
    assert rp.digest_items("\ufeffK-x-1 [x] first\nD-x-2 [x] two\n") == ([], ["K-x-1 [x] first", "D-x-2 [x] two"])
    assert rp.digest_items("\ufeff# head\nK-x-1 [x] first\n") == (["# head"], ["K-x-1 [x] first"])


def test_the_lines_a_places_leads_come_from():
    fns = [rc.Fn(name="save", kind="function", start=5, end=7), rc.Fn(name="Box", kind="class", start=10, end=30),
           rc.Fn(name="Box.grow", kind="method", start=12, end=14), rc.Fn(name="Box.grow", kind="method", start=20,
                                                                          end=22)]
    places = [{"file": "a.py", "function": "save", "line": 6},
              {"file": "a.py", "function": "Box.grow", "line": 21},  # the second of two of its name
              {"file": "a.py", "function": None, "line": 40},  # outside any function: 35-45
              {"file": "deploy/x.conf", "function": None, "line": 1}]  # not code the outline reads: the file
    spans = rp.place_spans(places, {"a.py": fns}, "SW2")
    assert spans["a.py"] == [(5, 7), (20, 22), (40 - rp.MODULE_LEAD_LINES, 40 + rp.MODULE_LEAD_LINES)]
    assert rp.in_spans(spans, "deploy/x.conf", 900) and not rp.in_spans(spans, "a.py", 13)
    whole = rp.place_spans([{"file": "a.py", "function": None, "line": 1}], {"a.py": fns}, "FL7")
    assert rp.in_spans(whole, "a.py", 25)  # FL7's place is the whole file
    viewer = rp.place_spans([{"file": "viewer/src/v.ts", "function": "draw", "line": 3}], {"viewer/src/v.ts": []},
                            "FL8", unmade={"viewer/src/v.ts"})
    assert rp.in_spans(viewer, "viewer/src/v.ts", 400)  # no outline without Node: the whole file, not 5 lines
    assert rp.on_short_list({"tool": "tsc", "rule": "6133"}) and not rp.on_short_list({"tool": "knip", "rule": ""})


def test_a_tool_servers_place_takes_its_whole_files_leads():
    """A tool server's place (FL2's, at line 1 of the tool) concerns the whole file: every lead of it rides along,
    not those of the five lines around line 1."""
    fns = [rc.Fn(name="main", kind="function", start=10, end=30), rc.Fn(name="serve", kind="function", start=40,
                                                                          end=60)]
    server = {"file": "tools/made_up_server.py", "function": None, "line": 1, "kind": "tool_server"}
    spans = rp.place_spans([server], {"tools/made_up_server.py": fns}, "FL2")
    assert rp.in_spans(spans, "tools/made_up_server.py", 25) and rp.in_spans(spans, "tools/made_up_server.py", 50)
    route = dict(server, kind="route")  # another kind of place at the same line: its own lines only
    assert not rp.in_spans(rp.place_spans([route], {"tools/made_up_server.py": fns}, "FL2"),
                           "tools/made_up_server.py", 25)


def test_job_md_asks_for_the_count_where_the_outline_could_not_be_made(tmp_path, capsys):
    """job.md's line for a file whose outline could not be made (the viewer's code without the compiler: the
    made-up repository has no viewer/node_modules) asks the reader to count, never gives 0."""
    repo, map_path, sweeps, sha = _repo(tmp_path)
    private = tmp_path / "private"
    code, text, _ = run(capsys, "packet", "U4", "--private", private, "--repo", repo, "--map", map_path)
    assert code == 0, text
    job = (private / "packets" / "U4" / "job.md").read_text(encoding="utf-8")
    assert re.search(r"^- viewer/src/widget\.ts: lines 1-\d+; the outline could not be made: count its functions "
                     r"yourself$", job, re.M), job
    assert "entries to count: 0" not in job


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
