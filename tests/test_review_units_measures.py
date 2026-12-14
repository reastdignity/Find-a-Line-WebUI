"""tools/review_units.py `measures` and `unused` (tools/review_measures.py) on made-up git repositories with a
made-up history: a sweeping commit, two tagged tasks that overlapped, a rule over its bytes, a field read nowhere,
a tool nothing refers to."""

import json
import textwrap

from test_review_units_tree import commit, git, make_repo, run, unit_map

import review_common as rc


KERNEL = textwrap.dedent('''\
    """Made-up kernels."""
    from numba import njit


    @njit
    def fast(a):
        # a comment
        total = 0
        for x in a:
            total += x
        return total


    def slow(a):
        """A docstring of
        two lines."""
        return sum(a)  # a trailing comment
    ''')


BIG_RULE = '---\r\npaths:\r\n  - "web/**"\r\n---\r\n# Big\r\n\r\n' + ("x" * 99 + "\r\n") * 162  # CRLF lines


def _history(tmp_path):
    """The made-up tree, then: a sweeping commit of 35 files; two tasks on branches whose commits overlap in time,
    each kept under a history/ tag and squashed onto main by a commit that names it; a rule over 16,000 bytes."""
    m = unit_map()
    m["units"][0]["patterns"] += ["kern.py"]
    repo, map_path, base = make_repo(tmp_path, {"kern.py": KERNEL}, the_map=m)
    sweep = {f"docs/notes/n{i}.md": f"note {i}\n" for i in range(34)}
    sweep["core/alpha.py"] = (repo / "core" / "alpha.py").read_text(encoding="utf-8").replace(
        "    total += 3\n", "    total += 300\n") + "\nLATER = 1\n"  # the sweep touches long_one
    commit(repo, sweep, "A sweeping change of 35 files", date="2026-01-02T12:00:00")
    beta = (repo / "core" / "beta.py").read_text(encoding="utf-8")
    for name, dates in (("t1", ("2026-01-03T12:00:00", "2026-01-05T12:00:00")),
                        ("t2", ("2026-01-04T12:00:00", "2026-01-06T12:00:00"))):
        git(repo, "checkout", "-q", "-b", name, "main")
        for n, date in enumerate(dates):
            commit(repo, {"core/beta.py": beta + f"\n\ndef {name}_{n}():\n    return {n}\n"}, f"{name} step {n}",
                   date=date)
        git(repo, "tag", "-a", f"history/{name}", "-m", f"the commits of {name}", date=dates[1])
        git(repo, "checkout", "-q", "main")
    commit(repo, {"core/beta.py": beta + "\n\ndef t1_1():\n    return 1\n"},
           "Task one\n\nIts commits: history/t1.", date="2026-01-07T12:00:00")
    beta = (repo / "core" / "beta.py").read_text(encoding="utf-8")
    commit(repo, {"core/beta.py": beta + "\n\ndef t2_1():\n    return 1\n",
                  ".claude/rules/big.md": BIG_RULE},
           "Task two\n\nIts commits: history/t2.", date="2026-01-08T12:00:00")
    return repo, map_path


def test_measures_on_a_made_up_history(tmp_path, capsys):
    repo, map_path = _history(tmp_path)
    out = tmp_path / "out"
    code, text, _ = run(capsys, "measures", "--repo", repo, "--map", map_path, "--out", out, "--fn-lines", "1")
    assert code == 0, text
    data = json.loads((out / "measures.json").read_text(encoding="utf-8"))
    head = git(repo, "rev-parse", "HEAD")
    assert data["commit"] == head and f"# Measures at {head[:10]}" in text
    files = data["files"]
    # the sweeping commit counts at N = 50 and with none left out, not at 30 or 20
    assert files["core/alpha.py"]["churn"] == {"all": 2, "le20": 1, "le30": 1, "le50": 2}
    assert files["core/beta.py"]["churn"]["le30"] == 3
    # code lines without docstrings, comments and blank lines; the kernel apart
    kern = files["kern.py"]
    assert kern["kernel_lines"] == 6  # @njit, def, total = 0, for, total +=, return
    assert kern["code_lines"] == 1 + 2  # the import, and slow's def and return
    # two tagged tasks whose spans overlapped, both on core/beta.py
    assert files["core/beta.py"]["branch_overlap"] == 1 and files["core/beta.py"]["tagged_tasks"] == 2
    cov = data["branch_overlap"]["coverage"]
    assert (cov["tags"], cov["commits_naming_a_tag"], cov["commits"]) == (2, 2, 4)
    # the rule over its bytes
    big = next(r for r in data["rule_pressure"] if r["rule"] == "big")
    # counted as tests/test_instructions.py counts: CRLF as LF, UTF-8 bytes
    assert big["bytes"] == len(BIG_RULE.replace("\r\n", "\n").encode("utf-8")) > 16_000 and big["share"] > 1
    # the tasks' spans are their own commits' times
    spans = {t["tag"]: (t["start"], t["end"]) for t in data["branch_overlap"]["tasks"]}
    day = 86400
    t1 = spans["history/t1"]
    assert t1[1] - t1[0] == 2 * day and spans["history/t2"][0] - t1[0] == day
    assert data["rule_pressure"][0]["rule"] == "big"
    # pairs: the two bullets of the made-up rule; the sum per file
    pairs = {r["rule"]: r for r in data["pairs"]["rules"]}
    assert pairs["core-rule"]["bullets"] == 2 and pairs["core-rule"]["cross_language"] == 1
    assert {b["rule"] for b in data["pairs"]["files"]["core/beta.py"]} == {"core-rule"}
    # rule gaps: the tool and the app have no rule
    assert data["rule_gaps"]["tools"]["paths"] == ["tools/gadget.py"]
    # pinned by tests: the made-up test patches alpha
    assert data["pinned"]["monkeypatch_targets"] == {"core.alpha": 1}
    # function churn of beta's load: the first commit and the two squashes
    churn = {(f["path"], f["name"]): f for f in data["function_churn"]}
    assert churn[("core/beta.py", "load")]["all"] >= 1
    # long_one: made in the first commit, touched by the sweeping one (35 files): counted at 50, not at 30 or 20
    assert {k: churn[("core/alpha.py", "long_one")][k] for k in ("all", "le20", "le30", "le50")} == \
        {"all": 2, "le20": 1, "le30": 1, "le50": 2}
    # docs drift: the code map names a function no code has
    assert any(d["name"] == "gone_name" for d in data["docs_drift"])
    assert not any(d["name"] == "outer" for d in data["docs_drift"])
    # each measure printed with its commit and its noise; the optional ones say what they need
    assert f"## Rule pressure (commit {head[:10]})" in text and "Known noise: tasks of mixed scope." in text
    assert "Not given: --ruff FILE" in text and "Not given: --junit FILE" in text


def test_measures_reads_ruff_jscpd_and_junit_files(tmp_path, capsys):
    repo, map_path, _ = make_repo(tmp_path)
    ruff = tmp_path / "ruff.json"
    ruff.write_text(json.dumps([{"code": "C901", "filename": str(repo / "core" / "beta.py"),
                                 "message": "`load` is too complex (12 > 10)", "location": {"row": 10}}]))
    jscpd = tmp_path / "jscpd.json"
    jscpd.write_text(json.dumps({"duplicates": [{"lines": 7, "firstFile": {"name": "core/alpha.py"},
                                                 "secondFile": {"name": "core/beta.py"}}]}))
    junit = tmp_path / "junit.xml"
    junit.write_text('<testsuites><testsuite><testcase classname="tests.test_alpha" name="test_outer" time="2.5"/>'
                     '</testsuite></testsuites>')
    out = tmp_path / "out"
    code, text, _ = run(capsys, "measures", "--repo", repo, "--map", map_path, "--out", out, "--ruff", ruff,
                        "--jscpd", jscpd, "--junit", junit)
    assert code == 0, text
    data = json.loads((out / "measures.json").read_text(encoding="utf-8"))
    assert data["branching"]["core/beta.py"]["max"] == 12
    assert data["duplicates"]["core/beta.py"] == {"clones": 1, "lines": 7}
    assert data["test_cost"].get("core.alpha") == {"seconds": 2.5, "test_files": 1}, data["test_cost"]


UNUSED_FILES = {
    "settings.py": textwrap.dedent('''\
        class Limits(BaseSettings):
            model_config = None
            used_one: int = 1
            never_read: int = 2
        '''),
    "core/reader.py": "from settings import Limits\n\n\ndef limit():\n    return Limits().used_one\n\n\n"
                      "def text(k):\n    return (t('a.used'), t(f'field.{k}.label'))\n",
    "locales/en.json": json.dumps({"a.used": "x", "b.unused": "y", "field.k.label": "z"}),
    "viewer/src/widget.css": ".used-class { color: red; }\n.lonely-class { color: blue; }\n",
    "viewer/src/panel.ts": 'export const cls = "used-class";\n',
    "metrics.py": 'SEEN = "findaline_seen_total"\nLONELY = "findaline_lonely"\n',
    "deploy/monitoring/grafana/dashboards/x.json": '{"expr": "rate(findaline_seen_total[5m])"}\n',
    "tools/lonely.py": '"""A made-up tool no file names."""\n',
}


def test_unused_finds_the_made_up_candidates(tmp_path, capsys):
    m = unit_map()
    m["units"][0]["patterns"] += ["settings.py", "locales/**", "metrics.py"]
    m["units"][2]["patterns"] += ["tools/lonely.py", "deploy/**"]
    repo, map_path, _ = make_repo(tmp_path, UNUSED_FILES, the_map=m)
    out = tmp_path / "out"
    code, text, _ = run(capsys, "unused", "--repo", repo, "--map", map_path, "--out", out)
    assert code == 0, text
    data = json.loads((out / "unused.json").read_text(encoding="utf-8"))
    scans = {s["scan"]: s for s in data["scans"]}
    symbols = {name: [c["symbol"] for c in s["candidates"]] for name, s in scans.items()}
    assert symbols["fields"] == ["Limits.never_read"]
    assert symbols["locale_keys"] == ["b.unused"] and scans["locale_keys"]["used_by_pattern"] == 1
    assert symbols["styles"] == [".lonely-class"]
    assert symbols["metrics"] == ["findaline_lonely"]
    assert symbols["tools"] == ["lonely.py"]
    assert "tools/lonely.py" in [c["file"] for c in scans["modules"]["candidates"]]
    gadget = next(t for t in data["tools"] if t["file"] == "tools/gadget.py")
    assert gadget["docs"] == 1 and not gadget["candidate"]  # the code map names it
    assert data["by_unit"]["U3"] and all(s["cannot_see"] for s in data["scans"])
    assert "Leads, not verdicts" in text


def test_named_files_and_rule_paths():
    tracked = ["deploy/vps.sh", "deploy/nginx/a.conf", "metrics.py", "viewer/src/types.ts",
               "viewer/src/coverage/types.ts"]
    text = "`deploy/nginx/` and `metrics.py`, `types.ts` (two files), `deploy/vps.sh::main`"
    assert rc.named_files(text, tracked) == ["deploy/nginx/a.conf", "metrics.py", "deploy/vps.sh"]
    assert rc.rule_regex("tests/**/test_*.py").match("tests/test_x.py")
    assert rc.rule_regex("viewer/src/**").match("viewer/src/a/b.ts")
    rule = rc.parse_rule("r", '---\r\npaths:\r\n  - "a/**"\r\n---\r\n## Must stay in sync\r\n\r\n- one\r\n  more\r\n'
                              '- two\r\n\r\n## Pitfalls\r\n- not a pair\r\n')
    assert rule.globs == ["a/**"] and rule.bullets == [(7, "one more"), (9, "two")]
    assert rule.bytes == len(rule.text.encode("utf-8")) and "\r" not in rule.text
