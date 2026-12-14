"""The commands `measures` and `unused` of tools/review_units.py (docs/code-review/spec.md, sections 3.9 and 3.8). Run
through tools/review_units.py; standard library only.

**measures** computes the table of section 3.9 on the tracked files of one commit and prints each measure with that
commit, per area and per file (Markdown on the screen; `--out DIR` writes measures.md and measures.json). History is
`main`'s first-parent history up to the commit (`--commit`, default HEAD): a task is one commit there.
- *code lines*: per file and function without docstrings, comments and blank lines; functions under a numba
  decorator (`njit`, `jit`, `vectorize`, ...) in their own column; nested functions per function.
- *branching*: ruff's complexity messages (`--ruff FILE`, ruff's JSON output); empty without it.
- *task churn*: per file the first-parent commits that touch it, leaving out those that touch more than N files,
  shown at N = 20, 30 and 50 (and with none left out). Per function (`git log -L` over the function's lines, by
  the commit's line numbers) for the functions of at least `--fn-lines` code lines (150) and those of at least 40
  in the files in the top `--fn-top-share` by churn (a tenth), at most `--fn-max` (400) of them, the largest
  first; `--fn-lines 0 --fn-top-share 0` computes none.
- *co-change*: pairs of files in one commit of at most `--bar` files (30), without docs/, viewer/dist/, locales/
  and tests/regression.json.
- *branch overlap*: the `history/*` tags: each tag's own commits (not reachable from the commit) give a task's
  span (first to last commit) and files; per file the pairs of tasks with overlapping spans that both touched it.
  The share of first-parent commits whose message names a tag is printed: only those have a span.
- *append-only hot spots*: files of which at least half of the (at least 5) commits only add lines, in one hunk;
  with how many of those commits belong to tagged tasks that overlapped another such task.
- *context of a change*: per task (a commit of at most `--bar` files) the bytes at its parent of the files it
  touched, of the rules whose `paths:` match one of them (the rules as at the parent) and of the code-map files of
  their units; median and 90th percentile per area.
- *pairs*: the bullets under "Must stay in sync" per rule; per file the bullets that name it; bullets that name
  files of two languages apart.
- *rule pressure*: a rule's bytes (CRLF as LF, as tests/test_instructions.py counts) of its 16,000.
- *rule gaps*: per area the files of the units that no rule's `paths:` matches.
- *structure pinned by tests*: `monkeypatch.setattr` (and `mock.patch`) targets per module; tests that read
  source; tests that import test modules.
- *test cost of a change*: per module the seconds of the test files that import it (`--junit FILE...`, pytest's
  JUnit files; read by tools/test_times.py); empty without them.
- *duplicates*: per file the duplicated lines of jscpd's JSON report (`--jscpd FILE`); empty without it.
- *docs drift*: names in backticks in the rules, the code maps and the README that no tracked code file holds
  (a word), and paths in backticks that name no tracked file.
- *fault density*: confirmed findings per 1,000 lines from the findings files of `--findings DIR`; empty without.
- *tests as structure*: tests per test file, the project's modules each imports, the helpers imported across
  test files.

**unused** gives the tool's own scans of section 3.8 as candidates per unit (a table; `--out DIR` writes unused.md
and unused.json): settings and `SearchParams` fields read nowhere, locale keys without a use, styles without a
use, metrics without a panel or alert, modules nothing imports, and for every file of `tools/` what refers to it
(docs, rules, tests, CI, code). A candidate is a lead, not a verdict: each scan says which dynamic uses of
docs/code-review/instructions/unused.md it cannot see.
"""

import argparse
import ast
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import review_common as rc  # noqa: E402

BARS = (20, 30, 50)
RULE_BYTES = 16_000
COCHANGE_SKIP = ("docs/", "viewer/dist/", "locales/")
COCHANGE_SKIP_FILES = ("tests/regression.json",)
RUNTIME_PREFIXES = ("~", "local/", "C:", "cache/", "runs/", "work/", "history/", "refs/", "origin/")
NOISE = {
    "code_lines": "numba kernels are long on purpose: their own column",
    "branching": "kernels; validators",
    "churn": "sweeping commits: those touching more than N files are left out (shown at N = 20, 30, 50)",
    "co_change": "tasks of mixed scope",
    "branch_overlap": "only tasks with a tag have a span: the coverage is printed",
    "append_only": "real growth, such as new sources",
    "context": "bytes are not tokens; past tasks, not future ones",
    "pairs": "one bullet can hold several pairs",
    "rule_pressure": "none",
    "rule_gaps": "deliberate for one-off tools",
    "pinned": "many patches are healthy seams",
    "test_cost": "fixtures that dominate",
    "duplicates": "parametrised code",
    "docs_drift": "prose words in backticks",
    "fault_density": "depends on what was read",
    "tests_structure": "none (counts, no run)",
}


# ---------------------------------------------------------------- shared set-up

class Scope:
    """The commit, its tracked files, their owners and areas."""

    def __init__(self, args):
        self.git = rc.Git(args.repo)
        self.commit = self.git.resolve(args.commit or "HEAD")
        self.short = self.git.short(self.commit)
        self.map_path = args.map or rc.default_map(self.git)
        self.map = rc.load_map(self.map_path)
        self.files = self.git.files(self.commit)
        self.of, _ = rc.owners(self.map, self.files)
        self.units = {u["id"]: u for u in self.map["units"]}
        self.notes: List[str] = []

    def area(self, path: str) -> str:
        return rc.area_of(self.map, self.of.get(path))

    def unit(self, path: str) -> Optional[str]:
        owner = self.of.get(path)
        return owner if owner and not owner.startswith("outside:") else None

    def in_units(self) -> List[str]:
        return [p for p in self.files if self.unit(p)]

    def text(self, path: str) -> str:
        return self.git.text(self.commit, path) or ""

    def code_files(self) -> List[str]:
        """Text files that hold code or configuration (not generated, not docs)."""
        return [p for p in self.files if p.endswith(rc.CODE_SUFFIXES) and not p.startswith(
            ("viewer/dist/", "docs/", "locales/")) and not p.endswith(("package-lock.json", "uv.lock"))]


# ---------------------------------------------------------------- history

class Task:
    def __init__(self, sha, parents, time, subject):
        self.sha, self.parents, self.time, self.subject = sha, parents, time, subject
        self.files: List[str] = []
        self.body = ""

    @property
    def parent(self) -> Optional[str]:
        return self.parents[0] if self.parents else None


def first_parent(git: rc.Git, commit: str) -> List[Task]:
    """`main`'s first-parent history up to a commit, newest first, each with the files it touched (a merge against
    its first parent) and its message."""
    out = git.run("log", "--first-parent", "--diff-merges=first-parent", "--no-renames", "-z",
                  "--format=%x01%H%x09%P%x09%at%x09%s%x02%B%x03", "--name-only", commit)
    tasks = []
    for chunk in out.split("\x01")[1:]:
        head, _, rest = chunk.partition("\x02")
        body, _, names = rest.partition("\x03")
        sha, parents, at, subject = (head.split("\t") + ["", "", "", ""])[:4]
        task = Task(sha, parents.split(), int(at or 0), subject)
        task.body = body
        task.files = [n.strip("\n") for n in names.split("\0") if n.strip("\n")]
        tasks.append(task)
    return tasks


def tags_of(git: rc.Git, commit: str, tasks: Sequence[Task]) -> List[dict]:
    """The `history/*` tags: their own commits' span and files (commits not reachable from the commit, made no
    later than it), and the first-parent commit whose message names the tag, if any."""
    raw = git.run("for-each-ref", "refs/tags/history", "--format=%(refname:short)%09%(objectname)%09%(*objectname)")
    commit_time = int(git.run("log", "-1", "--format=%ct", commit).strip() or 0)
    named = {}
    for task in tasks:
        for name in re.findall(r"history/[\w./-]+", task.body):
            named.setdefault(name.rstrip(".,;:)"), task.sha)
    out = []
    for line in raw.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        name, target = parts[0], (parts[2] if len(parts) > 2 and parts[2] else parts[1])
        log = git.run("log", "--no-renames", "-z", "--format=%x01%H%x09%at%x09%ct%x02", "--name-only", target,
                      "^" + commit, check=False)
        times, files = [], set()
        for chunk in log.split("\x01")[1:]:
            head, _, names = chunk.partition("\x02")
            fields = head.split("\t")
            if len(fields) >= 3:
                times += [int(fields[1]), int(fields[2])]
            files.update(n.strip("\n") for n in names.split("\0") if n.strip("\n"))
        if not times or max(times) > commit_time:
            continue
        out.append({"tag": name, "start": min(times), "end": max(times), "files": sorted(files),
                    "squash": named.get(name)})
    return out


def hunks(git: rc.Git, commit: str, bar: int, tasks: Sequence[Task]) -> Dict[str, List[Tuple[str, int, int]]]:
    """{path: [(sha, added, removed lines, hunks)]} of the first-parent commits of at most `bar` files, from one
    `git log -U0` pass (generated files, docs and lock files left out)."""
    small = {t.sha for t in tasks if len(t.files) <= bar}
    out = git.run("log", "--first-parent", "--diff-merges=first-parent", "--no-renames", "-U0", "--no-color",
                  "--format=%x01%H", commit, "--", ".", ":(exclude)viewer/dist", ":(exclude)docs",
                  ":(exclude)uv.lock", ":(exclude)viewer/package-lock.json")
    result: Dict[str, list] = defaultdict(list)
    sha, path, header, stats = None, None, False, None

    def flush():
        if sha in small and path and stats is not None:
            result[path].append((sha,) + tuple(stats))

    for line in out.split("\n"):
        if line.startswith("\x01"):
            flush()
            sha, path, stats = line[1:].strip(), None, None
        elif line.startswith("diff --git "):
            flush()
            path, header, stats = None, True, [0, 0, 0]
        elif header and line.startswith("+++ "):
            target = line[4:]
            path = target[2:] if target.startswith("b/") else None
        elif line.startswith("@@") and stats is not None:
            header = False
            m = re.match(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@", line)
            if m:
                removed = int(m.group(1)) if m.group(1) is not None else 1
                added = int(m.group(2)) if m.group(2) is not None else 1
                stats[0] += added
                stats[1] += removed
                stats[2] += 1
    flush()
    return result


# ---------------------------------------------------------------- the measures

def size_measure(scope: Scope) -> Tuple[dict, Dict[str, List[dict]]]:
    """Code lines per file and function; kernels apart; nested functions."""
    files, functions = {}, {}
    paths = scope.in_units()
    outlines, notes = rc.outlines(scope.git, scope.commit, paths)
    scope.notes += notes
    marked = rc.data_paths(scope.map)
    for path in paths:
        data = scope.git.blob(scope.commit, path)
        if data is None or rc.is_data(path, data, marked) or not path.endswith(rc.CODE_SUFFIXES) or \
                path.endswith(".json"):
            continue  # data files and JSON (dashboards, locales, catalogues' tables) hold no code lines
        text = data.decode("utf-8", "replace")
        code, note = rc.code_lines(path, text)
        if note:
            scope.notes.append(f"{path}: {note}")
        fns = outlines.get(path, [])
        rows = []
        kernel_lines = set()
        for fn in fns:
            if not fn.is_function:
                continue
            span = set(range(fn.start, fn.end + 1))
            nested = set()
            for s, e in fn.children:
                nested.update(range(s, e + 1))
            n_nested = sum(1 for g in fns if g.parent == fn.name and g.is_function)
            row = {"name": fn.name, "start": fn.start, "end": fn.end, "code_lines": len(code & span),
                   "own_code_lines": len((code & span) - nested), "nested": n_nested, "kernel": fn.kernel}
            rows.append(row)
            if fn.kernel:
                kernel_lines |= code & span
        files[path] = {"area": scope.area(path), "unit": scope.unit(path), "code_lines": len(code - kernel_lines),
                       "kernel_lines": len(kernel_lines), "functions": len(rows),
                       "nested_functions": sum(1 for f in fns if f.is_function and f.parent and
                                               any(g.name == f.parent and g.is_function for g in fns)),
                       "largest_function": max((r["code_lines"] for r in rows), default=0)}
        functions[path] = rows
    return files, functions


def churn_measure(scope: Scope, tasks: Sequence[Task]) -> Dict[str, dict]:
    out: Dict[str, dict] = defaultdict(lambda: {"all": 0, **{f"le{b}": 0 for b in BARS}})
    present = set(scope.files)
    for task in tasks:
        n = len(task.files)
        for path in task.files:
            if path not in present:
                continue
            row = out[path]
            row["all"] += 1
            for b in BARS:
                if n <= b:
                    row[f"le{b}"] += 1
    return dict(out)


def function_churn(scope: Scope, tasks: Sequence[Task], functions: Dict[str, List[dict]],
                   churn: Dict[str, dict], args) -> List[dict]:
    bar = args.bar
    key = f"le{bar}" if bar in BARS else "all"
    sizes = {p: (c.get(key) if key in c else c["all"]) for p, c in churn.items()}
    ranked = sorted((p for p in functions if sizes.get(p)), key=lambda p: -sizes[p])
    top = set(ranked[:int(round(len(ranked) * args.fn_top_share))]) if args.fn_top_share > 0 else set()
    chosen = []
    for path, rows in functions.items():
        for row in rows:
            if (args.fn_lines and row["code_lines"] >= args.fn_lines) or (path in top and row["code_lines"] >= 40):
                chosen.append((row["code_lines"], path, row))
    chosen.sort(key=lambda x: (-x[0], x[1], x[2]["start"]))
    if len(chosen) > args.fn_max:
        scope.notes.append(f"function churn: {len(chosen)} functions chosen, the largest {args.fn_max} computed "
                           "(--fn-max)")
        chosen = chosen[:args.fn_max]
    width = {t.sha: len(t.files) for t in tasks}
    out = []
    for _, path, row in chosen:
        log = scope.git.run("log", "-L", f"{row['start']},{row['end']}:{path}", "--first-parent", "-s",
                            "--format=%x01%H", scope.commit, check=False)
        shas = [ln[1:].strip() for ln in log.split("\n") if ln.startswith("\x01")]
        counts = {"all": len(shas), **{f"le{b}": sum(1 for s in shas if width.get(s, 0) <= b) for b in BARS}}
        out.append({"path": path, "name": row["name"], "code_lines": row["code_lines"], "area": scope.area(path),
                    **counts})
    return out


def cochange_measure(scope: Scope, tasks: Sequence[Task], bar: int) -> Tuple[List[dict], Dict[str, list]]:
    pairs: Counter = Counter()
    present = set(scope.files)
    for task in tasks:
        if len(task.files) > bar:
            continue
        files = sorted({p for p in task.files if p in present and not p.startswith(COCHANGE_SKIP)
                        and p not in COCHANGE_SKIP_FILES})
        for i, a in enumerate(files):
            for b in files[i + 1:]:
                pairs[(a, b)] += 1
    rows = [{"a": a, "b": b, "commits": n, "area_a": scope.area(a), "area_b": scope.area(b)}
            for (a, b), n in pairs.most_common() if n >= 2]
    partners: Dict[str, list] = defaultdict(list)
    for (a, b), n in pairs.items():
        partners[a].append((n, b))
        partners[b].append((n, a))
    best = {p: sorted(v, reverse=True)[:5] for p, v in partners.items()}
    return rows, best


def overlap_measure(scope: Scope, tasks: Sequence[Task], tags: Sequence[dict]) -> Tuple[dict, dict]:
    by_file: Dict[str, list] = defaultdict(list)
    for tag in tags:
        for path in tag["files"]:
            by_file[path].append(tag)
    present = set(scope.files)
    files = {}
    for path, touched in by_file.items():
        if path not in present:
            continue
        n = 0
        for i, a in enumerate(touched):
            for b in touched[i + 1:]:
                if a["start"] <= b["end"] and b["start"] <= a["end"]:
                    n += 1
        files[path] = {"tasks": len(touched), "overlapping_pairs": n, "area": scope.area(path)}
    named = sum(1 for t in tasks if re.search(r"history/[\w./-]+", t.body))
    first = min((tag["start"] for tag in tags), default=None)
    since = [t for t in tasks if first is not None and t.time >= first]
    coverage = {"tags": len(tags), "commits": len(tasks), "commits_naming_a_tag": named,
                "share": round(named / len(tasks), 3) if tasks else 0.0,
                "commits_since_the_first_tag": len(since),
                "share_since_the_first_tag": round(sum(1 for t in since if re.search(r"history/", t.body))
                                                   / len(since), 3) if since else 0.0}
    return files, coverage


def append_measure(scope: Scope, tasks: Sequence[Task], tags: Sequence[dict], bar: int) -> List[dict]:
    changes = hunks(scope.git, scope.commit, bar, tasks)
    tag_of = {}
    for tag in tags:
        if tag.get("squash"):
            tag_of[tag["squash"]] = tag
    present = set(scope.files)
    out = []
    for path, rows in changes.items():
        if path not in present or not scope.unit(path):
            continue
        appends = [r for r in rows if r[2] == 0 and r[3] == 1 and r[1] > 0]
        if len(appends) < 5 or len(appends) < 0.5 * len(rows):
            continue
        spans = [tag_of[r[0]] for r in appends if r[0] in tag_of]
        overlapped = 0
        for i, a in enumerate(spans):
            if any(j != i and a["start"] <= b["end"] and b["start"] <= a["end"] for j, b in enumerate(spans)):
                overlapped += 1
        out.append({"path": path, "area": scope.area(path), "commits": len(rows), "appends": len(appends),
                    "share": round(len(appends) / len(rows), 2), "appends_of_tagged_tasks": len(spans),
                    "appends_by_overlapping_tasks": overlapped})
    out.sort(key=lambda r: (-r["appends"], r["path"]))
    return out


def context_measure(scope: Scope, tasks: Sequence[Task], bar: int) -> Tuple[Dict[str, dict], List[dict]]:
    rules_by_tree: Dict[str, List[Tuple[rc.Rule, int]]] = {}
    per_area: Dict[str, List[int]] = defaultdict(list)
    rows = []
    for task in tasks:
        if not task.parent or not task.files or len(task.files) > bar:
            continue
        parent = task.parent
        files_bytes = 0
        for path in task.files:
            info = scope.git.info(parent, path)
            if info and info[0] == "blob":
                files_bytes += info[2]
        tree = scope.git.info(parent, ".claude/rules")
        rules: List[Tuple[rc.Rule, int]] = []
        if tree and tree[0] == "tree":
            if tree[1] not in rules_by_tree:
                listing = scope.git.run("ls-tree", "--name-only", "-z", f"{parent}:.claude/rules", check=False)
                found = []
                for name in [n for n in listing.split("\0") if n.endswith(".md")]:
                    text = scope.git.text(parent, ".claude/rules/" + name) or ""
                    rule = rc.parse_rule(name[:-3], text)
                    found.append((rule, rule.bytes))
                rules_by_tree[tree[1]] = found
            rules = rules_by_tree[tree[1]]
        rule_bytes = sum(b for rule, b in rules if any(rule.matches(p) for p in task.files))
        maps = {scope.units[u].get("code_map") for u in (scope.unit(p) for p in task.files) if u}
        map_bytes = 0
        for name in maps:
            if name:
                info = scope.git.info(parent, "docs/code-map/" + name)
                map_bytes += info[2] if info else 0
        total = files_bytes + rule_bytes + map_bytes
        areas = sorted({scope.area(p) for p in task.files if scope.unit(p)})
        for a in areas:
            per_area[a].append(total)
        rows.append({"commit": task.sha[:10], "files": len(task.files), "file_bytes": files_bytes,
                     "rule_bytes": rule_bytes, "code_map_bytes": map_bytes, "bytes": total, "areas": areas})
    summary = {a: {"tasks": len(v), "median": int(rc.percentile(v, 50)), "p90": int(rc.percentile(v, 90))}
               for a, v in sorted(per_area.items())}
    return summary, rows


def pairs_measure(scope: Scope, rules: Sequence[rc.Rule]) -> Tuple[List[dict], Dict[str, list]]:
    by_base: Dict[str, List[str]] = defaultdict(list)
    for p in scope.files:
        by_base[p.rsplit("/", 1)[-1]].append(p)
    per_rule, per_file = [], defaultdict(list)
    for rule in rules:
        cross = 0
        for line, text in rule.bullets:
            named = [p for p in rc.named_files(text, scope.files, by_base) if not p.startswith("tests/")]
            langs = {rc.language(p) for p in named} - {"docs", "other"}
            if len(langs) > 1:
                cross += 1
            for p in named:
                per_file[p].append({"rule": rule.name, "line": line, "cross_language": len(langs) > 1})
        per_rule.append({"rule": rule.name, "bullets": len(rule.bullets), "cross_language": cross})
    return per_rule, dict(per_file)


def gaps_measure(scope: Scope, rules: Sequence[rc.Rule]) -> Dict[str, dict]:
    out: Dict[str, dict] = {}
    for path in scope.in_units():
        area = scope.area(path)
        row = out.setdefault(area, {"files": 0, "without_rule": 0, "paths": []})
        row["files"] += 1
        if not any(rule.matches(path) for rule in rules):
            row["without_rule"] += 1
            row["paths"].append(path)
    return out


def test_files(scope: Scope) -> List[str]:
    return [p for p in scope.files if p.startswith("tests/") and p.endswith(".py")]


def pinned_and_structure(scope: Scope) -> Tuple[dict, dict]:
    """Structure pinned by tests and the suite's own numbers (no run)."""
    modules = {rc.module_name(p): p for p in scope.files if p.endswith(".py") and not p.startswith("docs/")}
    project = {m for m in modules if m and not m.startswith("test")}
    targets: Counter = Counter()
    reads_source, imports_tests = [], []
    tests_per_file, imported_per_file = {}, {}
    helpers: Dict[str, Set[str]] = defaultdict(set)
    for path in test_files(scope):
        text = scope.text(path)
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            continue
        aliases = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    aliases[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
            elif isinstance(node, ast.ImportFrom) and node.module:
                for a in node.names:
                    aliases[a.asname or a.name] = f"{node.module}.{a.name}"
        reads = False
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            owner = func.value.id if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) else ""
            patched = (name == "setattr" and owner == "monkeypatch") or \
                (name == "patch" and owner in ("mock", "unittest", "")) or (name == "object" and owner == "patch")
            if patched and node.args:
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    if name != "setattr" or len(node.args) <= 2:  # "module.name" given as one string
                        targets[first.value.rsplit(".", 1)[0]] += 1
                elif isinstance(first, (ast.Name, ast.Attribute)):
                    head, _, tail = ast.unparse(first).partition(".")
                    resolved = aliases.get(head, head)
                    targets[resolved + ("." + tail if tail else "")] += 1
            if name in ("getsource", "getsourcelines", "getsourcefile"):
                reads = True
            if name in ("open", "read_text", "read_bytes", "parse") and any(
                    isinstance(a, ast.Constant) and isinstance(a.value, str) and
                    a.value.endswith((".py", ".ts", ".tsx", ".mjs", ".css")) for a in ast.walk(node)):
                reads = True
        if reads:
            reads_source.append(path)
        imported = rc.imports_of(text, path)
        tests_imported = sorted(m for m in imported if m.split(".")[0].startswith(("test_", "conftest")))
        if tests_imported:
            imports_tests.append({"path": path, "imports": tests_imported})
        own = {m.split(".")[0] for m in imported} | {m for m in imported}
        imported_per_file[path] = sorted(m for m in own if m in project)
        for m in imported:
            top = m.split(".")[0]
            if top in modules and modules[top].startswith("tests/") and top != rc.module_name(path):
                helpers[top].add(path)
        tests_per_file[path] = sum(1 for node in ast.walk(tree) if isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"))
    per_module = Counter()
    for target, n in targets.items():  # the longest prefix that is a module of the project, else the target
        parts = target.split(".")
        found = next((".".join(parts[:i]) for i in range(len(parts), 0, -1) if ".".join(parts[:i]) in project),
                     target)
        per_module[found] += n
    pinned = {"monkeypatch_targets": dict(per_module.most_common()), "monkeypatch_total": sum(targets.values()),
              "tests_reading_source": reads_source, "tests_importing_test_modules": imports_tests}
    structure = {"tests_per_file": tests_per_file,
                 "modules_imported_per_file": {p: len(v) for p, v in imported_per_file.items()},
                 "helpers_imported_across_files": {h: sorted(v) for h, v in sorted(helpers.items())},
                 "imports": imported_per_file}
    return pinned, structure


def test_cost(scope: Scope, junit: Sequence[str], imports: Dict[str, List[str]]) -> dict:
    if not junit:
        return {}
    import importlib.util  # tools/test_times.py by its path: tests/ holds a test module of the same name
    spec = importlib.util.spec_from_file_location("review_test_times", os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "test_times.py"))
    test_times = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(test_times)
    per = test_times.per_file(test_times.read(junit))
    out: Dict[str, dict] = defaultdict(lambda: {"seconds": 0.0, "test_files": 0})
    for path, mods in imports.items():
        seconds = per.get(path, (0.0, 0))[0]
        for m in mods:
            out[m]["seconds"] += seconds
            out[m]["test_files"] += 1
    return {m: {"seconds": round(v["seconds"], 1), "test_files": v["test_files"]}
            for m, v in sorted(out.items(), key=lambda kv: -kv[1]["seconds"])}


def duplicates(scope: Scope, path: Optional[str]) -> dict:
    if not path:
        return {}
    with open(path, encoding="utf-8") as f:
        report = json.load(f)
    out: Dict[str, dict] = defaultdict(lambda: {"clones": 0, "lines": 0})
    for d in report.get("duplicates", []):
        for side in ("firstFile", "secondFile"):
            f = d.get(side) or {}
            name = (f.get("name") or "").replace("\\", "/")
            if not name:
                continue
            out[name]["clones"] += 1
            out[name]["lines"] += int(d.get("lines") or 0)
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["lines"]))


def branching(scope: Scope, path: Optional[str]) -> dict:
    if not path:
        return {}
    with open(path, encoding="utf-8") as f:
        messages = json.load(f)
    out: Dict[str, dict] = defaultdict(lambda: {"messages": 0, "max": 0, "functions": []})
    for m in messages:
        code = m.get("code") or ""
        if code not in ("C901", "PLR0911", "PLR0912", "PLR0913", "PLR0915"):
            continue
        name = (m.get("filename") or "").replace("\\", "/")
        top = scope.git.top.replace("\\", "/").rstrip("/") + "/"
        if name.lower().startswith(top.lower()):
            name = name[len(top):]
        row = out[name]
        row["messages"] += 1
        found = re.search(r"`([^`]+)`.*?\((\d+) > \d+\)", m.get("message") or "")
        if found:
            row["max"] = max(row["max"], int(found.group(2)))
            row["functions"].append(f"{found.group(1)} {code} {found.group(2)}")
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["max"]))


def words_of_code(scope: Scope) -> Set[str]:
    words: Set[str] = set()
    for path in scope.code_files():
        words.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", scope.text(path)))
    return words


def docs_drift(scope: Scope, words: Set[str]) -> List[dict]:
    sources = [p for p in scope.files if (p.startswith(".claude/rules/") or p.startswith("docs/code-map/"))
               and p.endswith(".md")] + [p for p in ("README.md",) if p in scope.files]
    tracked = set(scope.files)
    folders = {p.rsplit("/", i)[0] for p in scope.files for i in range(1, p.count("/") + 1)}
    out = []
    for doc in sources:
        for number, line in enumerate(scope.text(doc).splitlines(), 1):
            for span in re.findall(r"`([^`\n]+)`", line):
                span = span.strip()
                if " " in span or len(span) < 3:
                    continue
                if "/" in span and not span.startswith(("http", "--", "/")):
                    path = span.split("::")[0].rstrip("/").split(" ")[0]
                    if any(c in path for c in "<>{}$%\\") or path.startswith(RUNTIME_PREFIXES):
                        continue  # a placeholder, a run-time folder of the data, a tag or a branch
                    if "*" in path:
                        ok = any(rc.map_regex(path).match(p) for p in scope.files)
                    else:
                        ok = path in tracked or path in folders or any(p.endswith("/" + path) for p in tracked) \
                            or any(f.endswith("/" + path) for f in folders)
                    if not ok:
                        out.append({"doc": doc, "line": number, "name": span, "kind": "path"})
                    continue
                name = re.sub(r"\(.*\)$", "", span).strip(".")
                if not re.fullmatch(r"[A-Za-z_][\w.]*", name):
                    continue
                last = name.rsplit(".", 1)[-1]
                if last.startswith("_") and len(last) <= 6:
                    continue  # a suffix or a fragment (`_sum`, `_COUNT`)
                if "." in name and last in ("py", "ts", "tsx", "js", "mjs", "css", "json", "md", "sh", "yaml"):
                    continue  # a file name without its folder: too loose to judge
                if last not in words:
                    out.append({"doc": doc, "line": number, "name": span, "kind": "name"})
    return out


def fault_density(scope: Scope, folder: Optional[str], files: Dict[str, dict]) -> dict:
    if not folder:
        return {}
    counts: Counter = Counter()
    for root, _, names in os.walk(folder):
        for name in names:
            if not name.endswith(".json"):
                continue
            try:
                with open(os.path.join(root, name), encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            for item in data if isinstance(data, list) else []:
                if isinstance(item, dict) and item.get("verdict") == "confirmed" and item.get("file"):
                    counts[item["file"]] += 1
    out = {}
    for path, n in counts.items():
        lines = (files.get(path) or {}).get("code_lines", 0) + (files.get(path) or {}).get("kernel_lines", 0)
        out[path] = {"confirmed": n, "per_1000_lines": round(1000.0 * n / lines, 2) if lines else None}
    return out


def measures_data(scope: Scope, args) -> dict:
    tasks = first_parent(scope.git, scope.commit)
    rules = rc.rules_at(scope.git, scope.commit, scope.files)
    files, functions = size_measure(scope)
    churn = churn_measure(scope, tasks)
    fn_churn = function_churn(scope, tasks, functions, churn, args)
    cochange, partners = cochange_measure(scope, tasks, args.bar)
    tags = tags_of(scope.git, scope.commit, tasks)
    overlap, coverage = overlap_measure(scope, tasks, tags)
    appends = append_measure(scope, tasks, tags, args.bar)
    context, context_rows = context_measure(scope, tasks, args.bar)
    pairs_rules, pairs_files = pairs_measure(scope, rules)
    pinned, structure = pinned_and_structure(scope)
    words = words_of_code(scope)
    for path, row in files.items():
        row["churn"] = churn.get(path, {"all": 0})
        row["branch_overlap"] = overlap.get(path, {}).get("overlapping_pairs", 0)
        row["tagged_tasks"] = overlap.get(path, {}).get("tasks", 0)
        row["pairs"] = len(pairs_files.get(path, []))
        row["co_change_partners"] = [f"{b} ({n})" for n, b in partners.get(path, [])[:3]]
    return {
        "commit": scope.commit, "map": scope.map_path, "bar": args.bar, "notes": scope.notes,
        "noise": NOISE,
        "files": files, "functions": {p: [r for r in rows if r["code_lines"] >= 40] for p, rows in functions.items()},
        "function_churn": fn_churn,
        "co_change": cochange[:args.top * 10],
        "branch_overlap": {"coverage": coverage, "tasks": [{k: t[k] for k in ("tag", "start", "end", "squash")}
                                                           | {"files": len(t["files"])} for t in tags]},
        "append_only": appends,
        "context": {"per_area": context, "tasks": context_rows},
        "pairs": {"rules": pairs_rules, "files": pairs_files},
        "rule_pressure": sorted(({"rule": r.name, "bytes": r.bytes, "share": round(r.bytes / RULE_BYTES, 3)}
                                 for r in rules), key=lambda r: -r["bytes"]),
        "rule_gaps": gaps_measure(scope, rules),
        "pinned": pinned,
        "tests_structure": {k: v for k, v in structure.items() if k != "imports"},
        "test_cost": test_cost(scope, args.junit or [], structure["imports"]),
        "duplicates": duplicates(scope, args.jscpd),
        "branching": branching(scope, args.ruff),
        "docs_drift": docs_drift(scope, words),
        "fault_density": fault_density(scope, args.findings, files),
    }


def _area_rows(data: dict) -> List[list]:
    per: Dict[str, dict] = defaultdict(lambda: defaultdict(int))
    for path, row in data["files"].items():
        a = per[row["area"]]
        a["files"] += 1
        a["code"] += row["code_lines"]
        a["kernel"] += row["kernel_lines"]
        a["churn"] += row["churn"].get(f"le{data['bar']}", row["churn"].get("all", 0))
        a["overlap"] += row["branch_overlap"]
        a["pairs"] += row["pairs"]
        a["largest"] = max(a["largest"], row["largest_function"])
    ctx = data["context"]["per_area"]
    gaps = data["rule_gaps"]
    rows = []
    for area in sorted(per):
        a = per[area]
        c = ctx.get(area, {})
        g = gaps.get(area, {})
        rows.append([area, a["files"], a["code"], a["kernel"], a["largest"], a["churn"], a["overlap"],
                     c.get("median", ""), c.get("p90", ""), a["pairs"], f"{g.get('without_rule', 0)}/{g.get('files', 0)}"])
    return rows


def measures_markdown(data: dict, top: int) -> List[str]:
    c = data["commit"][:10]
    bar = data["bar"]
    out = [f"# Measures at {c}", "", f"Map: {data['map']}. Task: a first-parent commit; sweeping commits (more than "
           f"{bar} files) left out where a measure says so. Every number is of commit {c}.", ""]
    for note in data["notes"]:
        out.append(f"- note: {note}")
    out += ["", "## Per area", ""]
    out += rc.table(["area", "files", "code lines", "kernel lines", "largest function", f"churn (<= {bar})",
                     "branch overlap", "context median", "context p90", "pair bullets (sum per file)", "files without rule"],
                    _area_rows(data), "lrrrrrrrrrl")

    def section(title, key, header, rows, align=None, extra=None):
        out.extend(["", f"## {title} (commit {c})", "", f"Known noise: {data['noise'][key]}."])
        if extra:
            out.append(extra)
        out.append("")
        if rows:
            out.extend(rc.table(header, rows, align))
        else:
            out.append("(empty)")

    files = data["files"]
    by = lambda k: sorted(files.items(), key=lambda kv: -kv[1][k])[:top]  # noqa: E731
    section("Code lines, per file", "code_lines", ["file", "area", "code lines", "kernel lines", "functions",
                                                     "nested", "largest function"],
            [[p, r["area"], r["code_lines"], r["kernel_lines"], r["functions"], r["nested_functions"],
              r["largest_function"]] for p, r in by("code_lines")], "llrrrrr")
    fns = sorted(((p, f) for p, rows in data["functions"].items() for f in rows), key=lambda x: -x[1]["code_lines"])
    section("Code lines, per function", "code_lines", ["file", "function", "lines", "code lines", "own code lines",
                                                         "nested", "kernel"],
            [[p, f["name"], f"{f['start']}-{f['end']}", f["code_lines"], f["own_code_lines"], f["nested"],
              "yes" if f["kernel"] else ""] for p, f in fns[:top]], "llrrrrl")
    section("Branching", "branching", ["file", "messages", "largest", "functions"],
            [[p, r["messages"], r["max"], "; ".join(r["functions"][:3])] for p, r in
             list(data["branching"].items())[:top]], "lrrl",
            None if data["branching"] else "Not given: --ruff FILE (ruff check --output-format json).")
    churned = sorted(files.items(), key=lambda kv: -kv[1]["churn"].get(f"le{bar}", 0))[:top]
    section("Task churn, per file", "churn", ["file", "area", "all", "<= 50", "<= 30", "<= 20"],
            [[p, r["area"], r["churn"].get("all", 0), r["churn"].get("le50", 0), r["churn"].get("le30", 0),
              r["churn"].get("le20", 0)] for p, r in churned], "llrrrr")
    section("Task churn, per function", "churn", ["file", "function", "code lines", "all", "<= 50", "<= 30", "<= 20"],
            [[f["path"], f["name"], f["code_lines"], f["all"], f["le50"], f["le30"], f["le20"]] for f in
             sorted(data["function_churn"], key=lambda f: -f[f"le{bar}" if bar in BARS else "all"])[:top]],
            "llrrrrr")
    section("Co-change", "co_change", ["file", "file", "commits"],
            [[r["a"], r["b"], r["commits"]] for r in data["co_change"][:top]], "llr")
    cov = data["branch_overlap"]["coverage"]
    section("Branch overlap", "branch_overlap", ["file", "area", "tagged tasks", "overlapping pairs"],
            [[p, r["area"], r["tagged_tasks"], r["branch_overlap"]] for p, r in
             sorted(files.items(), key=lambda kv: -kv[1]["branch_overlap"])[:top] if r["branch_overlap"]], "llrr",
            f"Coverage: {cov['tags']} tags; {cov['commits_naming_a_tag']} of {cov['commits']} first-parent commits "
            f"name a tag ({100 * cov['share']:.1f} %), {100 * cov['share_since_the_first_tag']:.1f} % of the "
            f"{cov['commits_since_the_first_tag']} since the first tag.")
    section("Append-only hot spots", "append_only", ["file", "area", "commits", "appends", "share",
                                                     "of tagged tasks", "by overlapping tasks"],
            [[r["path"], r["area"], r["commits"], r["appends"], r["share"], r["appends_of_tagged_tasks"],
              r["appends_by_overlapping_tasks"]] for r in data["append_only"][:top]], "llrrrrr")
    section("Context of a change", "context", ["area", "tasks", "median bytes", "p90 bytes"],
            [[a, v["tasks"], v["median"], v["p90"]] for a, v in data["context"]["per_area"].items()], "lrrr")
    section("Pairs, per rule", "pairs", ["rule", "bullets", "across languages"],
            [[r["rule"], r["bullets"], r["cross_language"]] for r in data["pairs"]["rules"]], "lrr",
            f"{sum(r['bullets'] for r in data['pairs']['rules'])} bullets in "
            f"{sum(1 for r in data['pairs']['rules'] if r['bullets'])} rule files.")
    section("Pairs, per file", "pairs", ["file", "bullets", "rules", "across languages"],
            [[p, len(v), ", ".join(sorted({b['rule'] for b in v})), sum(1 for b in v if b["cross_language"])]
             for p, v in sorted(data["pairs"]["files"].items(), key=lambda kv: -len(kv[1]))[:top]], "lrlr")
    section("Rule pressure", "rule_pressure", ["rule", "bytes", f"share of {RULE_BYTES}"],
            [[r["rule"], r["bytes"], f"{100 * r['share']:.1f} %"] for r in data["rule_pressure"]], "lrr")
    section("Rule gaps", "rule_gaps", ["area", "files", "without a rule"],
            [[a, v["files"], v["without_rule"]] for a, v in sorted(data["rule_gaps"].items())], "lrr")
    pin = data["pinned"]
    section("Structure pinned by tests", "pinned", ["module", "monkeypatch targets"],
            [[m, n] for m, n in list(pin["monkeypatch_targets"].items())[:top]], "lr",
            f"{pin['monkeypatch_total']} targets in all; {len(pin['tests_reading_source'])} test files read source; "
            f"{len(pin['tests_importing_test_modules'])} import test modules.")
    section("Test cost of a change", "test_cost", ["module", "seconds", "test files"],
            [[m, v["seconds"], v["test_files"]] for m, v in list(data["test_cost"].items())[:top]], "lrr",
            None if data["test_cost"] else "Not given: --junit FILE... (pytest --junitxml).")
    section("Duplicates", "duplicates", ["file", "clones", "duplicated lines"],
            [[p, v["clones"], v["lines"]] for p, v in list(data["duplicates"].items())[:top]], "lrr",
            None if data["duplicates"] else "Not given: --jscpd FILE (jscpd's JSON report).")
    drift = data["docs_drift"]
    section("Docs drift", "docs_drift", ["doc", "line", "name", "kind"],
            [[d["doc"], d["line"], d["name"], d["kind"]] for d in drift[:top * 2]], "lrll",
            f"{len(drift)} names or paths in backticks that the code does not hold.")
    section("Fault density", "fault_density", ["file", "confirmed", "per 1,000 lines"],
            [[p, v["confirmed"], v["per_1000_lines"]] for p, v in data["fault_density"].items()], "lrr",
            None if data["fault_density"] else "Not given: --findings DIR (the findings files, with verdicts).")
    ts = data["tests_structure"]
    section("Tests as structure", "tests_structure", ["test file", "tests", "project modules imported"],
            [[p, n, ts["modules_imported_per_file"].get(p, 0)] for p, n in
             sorted(ts["tests_per_file"].items(), key=lambda kv: -kv[1])[:top]], "lrr",
            f"{len(ts['tests_per_file'])} test files, {sum(ts['tests_per_file'].values())} test functions; helpers "
            "imported across test files: " + (", ".join(f"{h} ({len(v)})" for h, v in
                                                   ts["helpers_imported_across_files"].items()) or "none") + ".")
    return out


def cmd_measures(args) -> int:
    scope = Scope(args)
    out_dir = rc.private_dir(args.out) if args.out else None
    data = measures_data(scope, args)
    text = "\n".join(measures_markdown(data, args.top))
    print(text)
    if out_dir:
        print("written", rc.write_text(out_dir, "measures.md", text))
        print("written", rc.write_json(out_dir, "measures.json", data))
    return 0


# ---------------------------------------------------------------- unused

UNSEEN = {
    "fields": "a field read through a built name (getattr with a variable, f\"{kind}_rate\"), a model dumped whole "
              "(model_dump, the schema the web app sends), a setting read from the environment by its prefix and "
              "named only in compose.yaml or an example file",
    "locale_keys": "keys built at run time whose pattern the scan did not recognise (a name built in several "
                   "steps, a key read from data); keys matched by a pattern are listed apart, as used by pattern",
    "styles": "class names built at run time beyond a literal prefix before ${...}; classes set by a library or "
              "by Python for the page; styles of elements chosen by tag or attribute only",
    "metrics": "a metric name built at run time; a panel or alert outside deploy/monitoring/grafana/; Telegraf's "
               "renames",
    "modules": "a module reached by importlib.import_module or __import__ with a built name, a process target "
               "started as `python <file>`, a source family reached through FAMILIES, a viewer module bundled by a "
               "Python test by its path",
    "tools": "a tool run by hand that no file names; a tool named only in a private note or the roadmap's prose "
             "without its file name",
}


def _python_trees(scope: Scope, paths: Iterable[str]) -> Dict[str, ast.AST]:
    out = {}
    for path in paths:
        try:
            out[path] = ast.parse(scope.text(path))
        except (SyntaxError, ValueError):
            scope.notes.append(f"{path}: does not parse")
    return out


def scan_fields(scope: Scope, trees: Dict[str, ast.AST], viewer_text: str) -> List[dict]:
    """Fields of the settings classes (a base named *Settings) and of SearchParams that no code reads."""
    classes = []
    for path in ("settings.py", "params.py"):
        tree = trees.get(path)
        if tree is None:
            continue
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            bases = [ast.unparse(b) for b in node.bases]
            if node.name == "SearchParams" or any(b.endswith("Settings") for b in bases):
                classes.append((path, node))
    viewer_words = set(re.findall(r"\w+", viewer_text))
    attrs: Counter = Counter()
    strings: Counter = Counter()
    for path, tree in trees.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                attrs[node.attr] += 1
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.isidentifier():
                strings[node.value] += 1
            elif isinstance(node, ast.keyword) and node.arg:
                strings[node.arg] += 1
    out = []
    for path, cls in classes:
        for stmt in cls.body:
            if not isinstance(stmt, ast.AnnAssign) or not isinstance(stmt.target, ast.Name):
                continue
            name = stmt.target.id
            if name.startswith("_") or name == "model_config":
                continue
            if attrs[name] == 0 and strings[name] == 0 and name not in viewer_words:
                out.append({"file": path, "symbol": f"{cls.name}.{name}", "line": stmt.lineno,
                            "detail": "no attribute read, no string and no word in the viewer"})
    return out


def _flatten(data, prefix=""):
    if isinstance(data, dict):
        for k, v in data.items():
            yield from _flatten(v, f"{prefix}.{k}" if prefix else k)
    else:
        yield prefix


def scan_locales(scope: Scope, code_text: str) -> Tuple[List[dict], int]:
    """Keys of locales/**/en.json that no code names, and the count used only by a pattern built at run time."""
    patterns = []
    for m in re.finditer(r"`([^`]*\$\{[^`]*)`", code_text):  # template literals
        body = m.group(1)
        if "." in body and re.fullmatch(r"[\w.${}()\[\]'\"-]+", body):  # key-like: no spaces
            patterns.append(re.escape(body).replace(r"\$\{", "${"))
    for m in re.finditer(r"f[\"']([^\"'\n]*\{[^\"'\n]*)[\"']", code_text):  # Python f-strings
        if "." in m.group(1) and re.fullmatch(r"[\w.{}()\[\]-]+", m.group(1)):
            patterns.append(re.escape(m.group(1)))
    for m in re.finditer(r"[\"']([\w-]+(?:\.[\w-]+)*\.)[\"']\s*\+", code_text):  # "prefix." + name
        patterns.append(re.escape(m.group(1)) + "PLACEHOLDER")
    regexes = []
    for p in patterns:
        rx = re.sub(r"\\?\$\\?\{[^}]*\\?\}|\\\{[^}]*\\\}|\{[^}]*\}", "PLACEHOLDER", p)
        rx = rx.replace("PLACEHOLDER", r"[\w.-]+")
        if rx.count(r"[\w.-]+") and len(re.sub(r"\[\\w\.-\]\+", "", rx)) >= 4:
            try:
                regexes.append(re.compile(rx + r"\Z"))
            except re.error:
                pass
    literals = set(re.findall(r"(?=[\"'`]([\w.-]{1,200})[\"'`])", code_text))  # key-like literals, overlapping
    out, by_pattern = [], 0
    for path in [p for p in scope.files if p.startswith("locales/") and p.endswith("en.json")]:
        try:
            keys = list(_flatten(json.loads(scope.text(path))))
        except ValueError:
            scope.notes.append(f"{path}: not JSON")
            continue
        for key in keys:
            if key in literals:
                continue
            if any(rx.match(key) for rx in regexes):
                by_pattern += 1
                continue
            out.append({"file": path, "symbol": key, "line": None, "detail": "no code names the key"})
    return out, by_pattern


def scan_styles(scope: Scope, code_text: str) -> List[dict]:
    prefixes = set(re.findall(r"([A-Za-z][\w-]*-)\$\{", code_text))
    tokens = set(re.findall(r"[\w-]+", code_text))
    out = []
    for path in [p for p in scope.files if p.endswith(".css") and p.startswith("viewer/src/")]:
        text = re.sub(r"/\*.*?\*/", "", scope.text(path), flags=re.S)
        seen = set()
        for number, line in enumerate(text.splitlines(), 1):
            if ":" in line and "{" not in line and "," not in line:
                continue  # a declaration, not a selector
            for name in re.findall(r"(?<![\w\d)])\.([A-Za-z_][\w-]*)", line):
                if name in seen:
                    continue
                seen.add(name)
                if name in tokens:
                    continue
                if any(name.startswith(p) for p in prefixes):
                    continue
                out.append({"file": path, "symbol": "." + name, "line": number, "detail": "no code names the class"})
    return out


def scan_metrics(scope: Scope) -> List[dict]:
    panels = "\n".join(scope.text(p) for p in scope.files if p.startswith("deploy/monitoring/grafana/"))
    out = []
    for path in [p for p in ("metrics.py",) if p in scope.files]:
        seen = set()
        for number, line in enumerate(scope.text(path).splitlines(), 1):
            for name in re.findall(r"[\"'](findaline_[a-z0-9_]+)[\"']", line):
                if name in seen:
                    continue
                seen.add(name)
                if name not in panels:
                    out.append({"file": path, "symbol": name, "line": number,
                                "detail": "no dashboard or alert rule names it"})
    return out


def scan_modules(scope: Scope, trees: Dict[str, ast.AST]) -> List[dict]:
    py = [p for p in scope.files if p.endswith(".py") and not p.startswith("docs/")]
    names = {rc.module_name(p): p for p in py}
    imported_by: Dict[str, Set[str]] = defaultdict(set)
    strings: Set[str] = set()
    for path in py:
        text = scope.text(path)
        for m in rc.imports_of(text, path):
            parts = m.split(".")
            for i in range(1, len(parts) + 1):
                imported_by[".".join(parts[:i])].add(path)
        strings.update(re.findall(r"[\"']([\w.]+)[\"']", text))
    all_text = "\n".join(scope.text(p) for p in scope.files if p.endswith((".yml", ".yaml", ".sh", ".toml", ".bat"))
                         or p in ("Dockerfile", "compose.yaml"))
    out = []
    for module, path in sorted(names.items(), key=lambda kv: kv[1]):
        if not module or path.startswith("tests/") or path.endswith("__init__.py"):
            continue
        tree = trees.get(path)
        script = tree is not None and any(isinstance(n, ast.If) and "__main__" in ast.unparse(n.test)
                                          for n in tree.body)
        users = {u for u in imported_by.get(module, set()) if u != path}
        if users - {u for u in users if u.startswith("tests/")}:
            continue
        if script or path.rsplit("/", 1)[-1] in all_text or module in strings:
            continue
        detail = "imported only by tests" if users else "nothing imports it"
        out.append({"file": path, "symbol": module, "line": None, "detail": detail})
    # the viewer: a module no other viewer file imports and no entry point names
    viewer = [p for p in scope.files if p.startswith("viewer/src/") and p.endswith((".ts", ".tsx"))]
    entry_text = "\n".join(scope.text(p) for p in scope.files if p.startswith("viewer/") and p.endswith(".mjs"))
    tests_text = "\n".join(scope.text(p) for p in scope.files if p.startswith("tests/") and p.endswith(".py"))
    used = set()
    for path in [p for p in scope.files if p.startswith("viewer/") and p.endswith((".ts", ".tsx", ".mjs", ".js"))
                 and not p.startswith("viewer/dist/")]:
        folder = path.rsplit("/", 1)[0]
        for spec in re.findall(r"(?:from|import)\s*\(?\s*[\"'](\.{1,2}/[^\"']+)[\"']", scope.text(path)):
            target = os.path.normpath(os.path.join(folder, spec)).replace("\\", "/")
            for ext in ("", ".ts", ".tsx", ".js", "/index.ts", "/index.tsx"):
                used.add(target + ext)
    for path in viewer:
        stem = path.rsplit(".", 1)[0]
        if path in used or stem in used:
            continue
        rel = path[len("viewer/"):]
        if rel in entry_text or path in tests_text or rel in tests_text:
            continue
        out.append({"file": path, "symbol": path.rsplit("/", 1)[-1], "line": None,
                    "detail": "no viewer file imports it and no entry point or test names it"})
    return out


def tool_references(scope: Scope) -> List[dict]:
    kinds = (("docs", lambda p: p.startswith("docs/") or p in ("README.md", "getting-started.md")),
             ("rules", lambda p: p.startswith(".claude/") or p == "CLAUDE.md"),
             ("tests", lambda p: p.startswith("tests/")),
             ("CI", lambda p: p.startswith(".github/")))
    texts = {p: scope.text(p) for p in scope.files if p.endswith(rc.CODE_SUFFIXES + (".md",)) or
             p in ("Dockerfile",)}
    texts = {p: t for p, t in texts.items() if not p.startswith("viewer/dist/")}
    imports = {p: rc.imports_of(t, p) for p, t in texts.items() if p.endswith(".py")}
    out = []
    for tool in [p for p in scope.files if p.startswith("tools/") and p.count("/") == 1]:
        base = tool.rsplit("/", 1)[1]
        stem = base.rsplit(".", 1)[0]
        refs: Dict[str, List[str]] = defaultdict(list)
        for path, text in texts.items():
            if path == tool:
                continue
            hit = base in text or (path.endswith(".py") and stem in imports.get(path, set()))
            if not hit:
                continue
            kind = next((k for k, test in kinds if test(path)), "code")
            refs[kind].append(path)
        own_test = f"tests/test_{stem}.py"
        others = [p for ps in refs.values() for p in ps if p != own_test]
        out.append({"file": tool, "unit": scope.unit(tool), "docs": len(refs["docs"]), "rules": len(refs["rules"]),
                    "tests": len(refs["tests"]), "CI": len(refs["CI"]), "code": len(refs["code"]),
                    "candidate": not others,
                    "referred_by": {k: sorted(v) for k, v in refs.items()}})
    return out


def unused_data(scope: Scope) -> dict:
    py = [p for p in scope.files if p.endswith(".py") and not p.startswith("docs/")]
    trees = _python_trees(scope, py)
    viewer_text = "\n".join(scope.text(p) for p in scope.files if rc.is_viewer_code(p))
    code_text = "\n".join(scope.text(p) for p in scope.files if (p.endswith((".py", ".ts", ".tsx", ".js", ".mjs",
                                                                               ".html"))
                                                                  and not p.startswith(("viewer/dist/", "docs/"))))
    locale_rows, by_pattern = scan_locales(scope, code_text)
    tools = tool_references(scope)
    scans = [
        {"scan": "fields", "what": "settings and SearchParams fields read nowhere",
         "candidates": scan_fields(scope, trees, viewer_text)},
        {"scan": "locale_keys", "what": "locale keys without a use", "candidates": locale_rows,
         "used_by_pattern": by_pattern},
        {"scan": "styles", "what": "styles (CSS classes of viewer/src) without a use",
         "candidates": scan_styles(scope, code_text)},
        {"scan": "metrics", "what": "metrics without a panel or an alert rule", "candidates": scan_metrics(scope)},
        {"scan": "modules", "what": "modules nothing imports (Python, and the viewer's modules)",
         "candidates": scan_modules(scope, trees)},
        {"scan": "tools", "what": "files of tools/ nothing refers to but their own test",
         "candidates": [{"file": t["file"], "symbol": t["file"].rsplit("/", 1)[1], "line": None,
                         "detail": f"tests {t['tests']}"} for t in tools if t["candidate"]]},
    ]
    by_unit: Dict[str, list] = defaultdict(list)
    for scan in scans:
        scan["cannot_see"] = UNSEEN[scan["scan"]]
        for c in scan["candidates"]:
            c["unit"] = scope.unit(c["file"]) or scope.of.get(c["file"]) or "none"
            by_unit[c["unit"]].append({"scan": scan["scan"], **{k: v for k, v in c.items() if k != "unit"}})
    return {"commit": scope.commit, "map": scope.map_path, "notes": scope.notes, "scans": scans,
            "by_unit": dict(sorted(by_unit.items())), "tools": tools}


def unused_markdown(data: dict) -> List[str]:
    c = data["commit"][:10]
    out = [f"# Unused-code candidates at {c}", "", "Leads, not verdicts: each scan names the dynamic uses it cannot "
           "see (docs/code-review/instructions/unused.md).", ""]
    for note in data["notes"]:
        out.append(f"- note: {note}")
    out += ["", "| scan | candidates | cannot see |", "|---|---:|---|"]
    for s in data["scans"]:
        extra = f" (and {s['used_by_pattern']} used only by a pattern)" if "used_by_pattern" in s else ""
        out.append(f"| {s['what']} | {len(s['candidates'])}{extra} | {s['cannot_see']} |")
    out += ["", "## Per unit", ""]
    out += rc.table(["unit"] + [s["scan"] for s in data["scans"]],
                    [[u] + [sum(1 for r in rows if r["scan"] == s["scan"]) for s in data["scans"]]
                     for u, rows in data["by_unit"].items()], "l" + "r" * len(data["scans"]))
    for s in data["scans"]:
        out += ["", f"## {s['what']} (commit {c})", ""]
        out += rc.table(["unit", "file", "symbol", "line", "detail"],
                        [[r["unit"], r["file"], r["symbol"], r["line"] or "", r["detail"]] for r in s["candidates"]],
                        "lllrl") if s["candidates"] else ["(none)"]
    out += ["", f"## What refers to each file of tools/ (commit {c})", ""]
    out += rc.table(["tool", "unit", "docs", "rules", "tests", "CI", "code", "only its own test or nothing"],
                    [[t["file"], t["unit"] or "", t["docs"], t["rules"], t["tests"], t["CI"], t["code"],
                      "yes" if t["candidate"] else ""] for t in data["tools"]], "llrrrrrl")
    return out


def cmd_unused(args) -> int:
    scope = Scope(args)
    out_dir = rc.private_dir(args.out) if args.out else None
    data = unused_data(scope)
    text = "\n".join(unused_markdown(data))
    print(text)
    if out_dir:
        print("written", rc.write_text(out_dir, "unused.md", text))
        print("written", rc.write_json(out_dir, "unused.json", data))
    return 0


def add_parsers(add) -> None:
    m = add("measures", "the structural measures of section 3.9, per area and per file")
    m.add_argument("--out", help="write measures.md and measures.json into this folder (outside the tracked tree)")
    m.add_argument("--bar", type=int, default=30, help="a commit of more files sweeps and is left out (default 30)")
    m.add_argument("--top", type=int, default=15, help="rows per list in the Markdown (default 15)")
    m.add_argument("--fn-lines", type=int, default=150,
                   help="function churn for functions of at least this many code lines (default 150; 0: none)")
    m.add_argument("--fn-top-share", type=float, default=0.10,
                   help="and for those of at least 40 code lines in this top share of files by churn (default 0.10)")
    m.add_argument("--fn-max", type=int, default=400, help="at most this many functions, the largest (default 400)")
    m.add_argument("--ruff", help="ruff's JSON output (ruff check --output-format json): branching")
    m.add_argument("--jscpd", help="jscpd's JSON report: duplicates")
    m.add_argument("--junit", nargs="+", help="pytest's JUnit files of one run: the test cost of a change")
    m.add_argument("--findings", help="a folder of findings files with verdicts: fault density")
    m.set_defaults(run=cmd_measures)
    u = add("unused", "the tool's own scans for unused code, as candidates per unit")
    u.add_argument("--out", help="write unused.md and unused.json into this folder (outside the tracked tree)")
    u.set_defaults(run=cmd_unused)
