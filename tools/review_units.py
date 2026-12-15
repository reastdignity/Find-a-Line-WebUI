"""Run by hand: the helper tool of the code review programme (docs/code-review/spec.md, section 5.3). Glue over git,
Python's `ast` and the unit map (docs/code-review/units.json); standard library only (the viewer's outlines use the
TypeScript compiler already in viewer/node_modules, when Node is there).

    python tools/review_units.py check    [--commit C]               # every tracked file in one unit or group
    python tools/review_units.py sizes    [--commit C] [--unit U] [--out DIR]
    python tools/review_units.py measures [--commit C] [--out DIR] [--ruff F] [--jscpd F] [--junit F...]
                                          [--findings DIR] [--fn-lines N --fn-top-share F --fn-max N]
    python tools/review_units.py unused   [--commit C] [--out DIR]
    python tools/review_units.py places   SWEEP [--commit C] [--parts K | --per-run N] [--chain FILE]
                                          [--since C --picked A,B] [--out DIR]
    python tools/review_units.py packet   ID --private DIR [--commit C]   # S2, W1a, SW2p1, late-W2a, late-web
                                          [--all-leads] [--digest-matched-only]
    python tools/review_units.py changed  --since C [--commit D] [--without A,B] [--picked A,B] [--private DIR]
                                          [--out DIR]
    python tools/review_units.py validate FINDINGS.json [--account FILE] [--commit C] [--places F] [--late F]
    python tools/review_units.py ledger   --private DIR [--id ID --kind K --stage S --state S ...]

Every command takes `--repo PATH` (default: the repository of the current folder) and `--map PATH` (default:
docs/code-review/units.json of the repository's working tree). Files are read from the commit (`--commit`, default
HEAD) through git, never from the folder tree. Output files go only outside a repository or into a folder its
repository ignores (`local/`): the tool refuses the tracked tree, since the repository is public.

- `check`: expands the map's patterns over the commit's tracked files; names every file with no owner or two,
  every pattern that owns nothing, every test, rule or code-map file a unit names that does not exist, a unit
  without its reading, a half (`parts`) whose names are not in its file, and, at the map's own commit, every file
  or line count of the map that differs. Exit 1 on any.
- `sizes`: per unit its files, lines (newlines of the blob; the map's data files not counted), bytes and tokens
  (estimated as bytes / 3.5, review_common.BYTES_PER_TOKEN); per file its functions with their line ranges; a half
  of a file with its range, cut at the name the map gives.
- `validate`: a findings file against instructions/common.md (every field, `null` only for `known` and `fix`, the
  id's form, `lens`, `grade`, `bites`, `evidence`, `known`, `changes`, `private`; `lines` a line, a range or
  several, other files' lines after a semicolon, from line 1; claims, whose `grade` is left out, null or empty; a
  verifier's fields), and with `--account` the read account in the form of common.md's "The form, exactly"
  (`check_account`): per file `<file>: <read> of <all>` against the outline's entries (review_common's
  `counted_entries`, the number `packet` prints), one file line a file, a function the unit's outline lacks named
  in a function's form, a function over 40 lines without a line that is its own (`_tie`) or a `not read:` name
  under its file's line (`_not_read_entries`), the count of `not read:` names (names only: a sentence names
  nothing), a `not read:` name of an entry whose file's line says every entry read, the closing line and its counts
  (`files=` the unit's files); a sweep agent's table (`place_rows`: rows with or without bars, the rows marked
  `added` not counted in `places=`, a second table's rows only in a place's shape (a root file without a suffix
  there: one of the part's places, or under the places' own header), a summary's rows not; with
  `--places` the rows compared with the part's places by file and line: `compare_places`); the catch-up's two
  forms. With `--account` also the findings' files against the commit (`check_finding_files`: a file it does not
  have, a line beyond a file's end); without it, and where the commit cannot be read (a note says so), `lines` is
  checked for its form only. Exit 1 on any problem, each named.
- `ledger`: adds or updates a row of `ledger.json` in `--private DIR` (instructions/templates.md) and prints the
  table; an unknown kind, stage or state is refused.
- The others: tools/review_measures.py (`measures`, `unused`), tools/review_places.py (`places`, `packet`) and
  tools/review_changed.py (`changed`, `places --since`, the catch-up's packets), each with its docstring;
  tools/review_common.py holds what they share.
"""

import argparse
import json
import os
import re
import sys
from typing import Collection, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import review_common as rc  # noqa: E402

# ---------------------------------------------------------------- the halves of a file

PART_FROM = re.compile(r"\bfrom the (top|function|class|method|route)\b ?([^\s,:]*)")
PART_TO = re.compile(r"\bto (?:the end of )?(?:the |[\w.]+'s nested )(function|class|method|route) ([^\s,:]+)")


def _find(fns: Sequence[rc.Fn], kind: str, name: str) -> Optional[rc.Fn]:
    if kind == "route":
        hits = [f for f in fns if f.route == name]
    else:
        want = "class" if kind == "class" else None
        hits = [f for f in fns if f.name.rsplit(".", 1)[-1] == name and
                ((f.kind == "class") if want else f.is_function)]
    hits.sort(key=lambda f: (f.name.count("."), f.start))
    return hits[0] if hits else None


def halves(unit: dict, fns: Sequence[rc.Fn], n_lines: int) -> Tuple[List[dict], List[str]]:
    """The halves of a unit read by two agents (the map's `parts`): [{id, start, end, text}] and the problems. The
    second half begins at the name the map gives (`from the class X`, `from the route /x`); the first ends the
    line before; the name the first half ends with (`to the function y`) must lie before the cut."""
    parts = unit.get("parts") or []
    if not parts:
        return [], []
    problems: List[str] = []
    rows = []
    for text in parts:
        pid = text.split(",", 1)[0].strip()
        start, to = PART_FROM.search(text), PART_TO.search(text)
        rows.append({"id": pid, "text": text, "from": start.groups() if start else None,
                     "to": to.groups() if to else None})
    if len(rows) != 2:
        return [], [f"{unit['id']}: parts are two halves, the map gives {len(rows)}"]
    first, second = rows
    if not first["from"] or first["from"][0] != "top":
        problems.append(f"{unit['id']}: the first half does not start 'from the top'")
    if not second["from"] or second["from"][0] == "top":
        problems.append(f"{unit['id']}: the second half names no place where it begins")
        return [], problems
    kind, name = second["from"]
    found = _find(fns, kind, name)
    if found is None:
        problems.append(f"{unit['id']}: the {kind} {name} where {second['id']} begins is not in the file")
        return [], problems
    cut = found.start
    if first["to"]:
        tkind, tname = first["to"]
        end = _find(fns, tkind, tname)
        if end is None:
            problems.append(f"{unit['id']}: the {tkind} {tname} where {first['id']} ends is not in the file")
        elif end.start >= cut:
            problems.append(f"{unit['id']}: the {tkind} {tname} where {first['id']} ends lies after the cut "
                            f"at line {cut}")
    return ([{"id": first["id"], "start": 1, "end": cut - 1, "text": first["text"]},
             {"id": second["id"], "start": cut, "end": n_lines, "text": second["text"]}], problems)


# ---------------------------------------------------------------- shared set-up

class Context:
    """The repository, the commit and the map of one command."""

    def __init__(self, args):
        self.git = rc.Git(args.repo)
        self.commit = self.git.resolve(getattr(args, "commit", None) or "HEAD")
        self.short = self.git.short(self.commit)
        self.map_path = args.map or rc.default_map(self.git)
        self.map = rc.load_map(self.map_path)
        self._files = None
        self._of = None

    @property
    def files(self) -> List[str]:
        if self._files is None:
            self._files = self.git.files(self.commit)
        return self._files

    @property
    def of(self) -> Dict[str, str]:
        if self._of is None:
            self._of, self.owner_problems = rc.owners(self.map, self.files)
        return self._of

    def unit_files(self, uid: str) -> List[str]:
        return [p for p in self.files if self.of.get(p) == uid]


def resolve_unit(ctx: Context, uid: str) -> Tuple[dict, Optional[dict], List[str]]:
    """A unit or a half (`W1a`): (unit, the half or None, its files)."""
    unit = rc.unit_by_id(ctx.map, uid)
    if unit is not None:
        return unit, None, ctx.unit_files(uid)
    for unit in ctx.map["units"]:
        for text in unit.get("parts") or []:
            if text.split(",", 1)[0].strip() == uid:
                files = ctx.unit_files(unit["id"])
                path = files[0] if files else None
                if path is None:
                    raise rc.Refused(f"the unit {unit['id']} owns no file at {ctx.short}")
                fns, _ = rc.outlines(ctx.git, ctx.commit, [path])
                data = ctx.git.blob(ctx.commit, path)
                found, problems = halves(unit, fns.get(path, []), rc.line_count(data))
                for half in found:
                    if half["id"] == uid:
                        half["path"] = path
                        return unit, half, files
                raise rc.Refused(f"the half {uid} cannot be cut: {'; '.join(problems)}")
    raise rc.Refused(f"no such unit or half in the map: {uid}")


# ---------------------------------------------------------------- check

def cmd_check(args) -> int:
    ctx = Context(args)
    m, paths = ctx.map, ctx.files
    of = ctx.of
    problems = list(ctx.owner_problems)
    names = set(paths)
    ids = [u.get("id") for u in m["units"]]
    for uid in sorted({i for i in ids if ids.count(i) > 1}):
        problems.append(f"unit id given twice: {uid}")
    orders = {}
    for unit in m["units"]:
        uid = unit.get("id")
        for test in unit.get("tests", []):
            if f"tests/test_{test}.py" not in names:
                problems.append(f"no such test file: {uid} {test}")
        for rule in unit.get("rules", []):
            if f".claude/rules/{rule}.md" not in names:
                problems.append(f"no such rule: {uid} {rule}")
        if unit.get("code_map") and f"docs/code-map/{unit['code_map']}" not in names:
            problems.append(f"no such code map: {uid} {unit['code_map']}")
        if not unit.get("read"):
            problems.append(f"unit without a reading: {uid}")
        elif str(unit["read"]).startswith("tier"):
            if not unit.get("order"):
                problems.append(f"unit read in {unit['read']} without an order: {uid}")
            else:
                orders.setdefault(unit["order"], []).append(uid)
    for order, uids in sorted(orders.items()):
        if len(uids) > 1:
            problems.append(f"two units with the order {order}: {uids}")

    marked = rc.data_paths(m)
    lines = {}
    for path in paths:
        if of.get(path, "").startswith("outside:") or path not in of:
            continue
        data = ctx.git.blob(ctx.commit, path)
        lines[path] = None if rc.is_data(path, data, marked) else rc.line_count(data)
    for unit in m["units"]:
        if unit.get("parts"):
            files = ctx.unit_files(unit["id"])
            if len(files) != 1:
                problems.append(f"{unit['id']}: a unit read as two halves owns one file, it owns {len(files)}")
                continue
            fns, _ = rc.outlines(ctx.git, ctx.commit, files)
            _, found = halves(unit, fns.get(files[0], []), lines.get(files[0]) or 0)
            problems += found

    at_map_commit = False
    if m.get("commit"):
        try:
            at_map_commit = ctx.git.resolve(str(m["commit"])) == ctx.commit
        except rc.Refused:
            problems.append(f"the map's commit {m['commit']} is not in the repository")
    if at_map_commit:
        for unit in m["units"]:
            listed = {e[0]: e[1] for e in unit.get("files", []) if isinstance(e, list) and len(e) == 2}
            got = {p: lines.get(p) for p in ctx.unit_files(unit["id"])}
            for p in sorted(set(listed) | set(got)):
                if p not in got:
                    problems.append(f"the map lists a file its patterns do not give: {unit['id']} {p}")
                elif p not in listed:
                    problems.append(f"the map does not list a file of its patterns: {unit['id']} {p}")
                elif listed[p] != got[p]:
                    problems.append(f"the map's lines differ: {unit['id']} {p} {listed[p]} against {got[p]}")
            total = sum(v or 0 for v in got.values())
            if unit.get("lines") is not None and unit["lines"] != total:
                problems.append(f"the map's lines of {unit['id']} differ: {unit['lines']} against {total}")
        for group, value in (m.get("outside") or {}).items():
            got = sum(1 for p in paths if of.get(p) == "outside:" + group)
            if value.get("files") is not None and value["files"] != got:
                problems.append(f"the map's count of outside:{group} differs: {value['files']} against {got}")

    in_units = sum(1 for p in paths if p in of and not of[p].startswith("outside:"))
    outside = {g: sum(1 for p in paths if of.get(p) == "outside:" + g) for g in (m.get("outside") or {})}
    print(f"commit {ctx.short}: {len(paths)} tracked files, {len(m['units'])} units (map {ctx.map_path}, of "
          f"{m.get('commit', '?')})")
    rows = []
    for unit in m["units"]:
        files = ctx.unit_files(unit["id"])
        rows.append([unit["id"], unit.get("area", ""), unit.get("read", ""), len(files),
                     sum(lines.get(p) or 0 for p in files), unit.get("name", "")])
    print("\n".join(rc.table(["unit", "area", "read", "files", "lines", "name"], rows, "lllrrl")))
    print(f"in units {in_units} in {len(m['units'])} units; outside {sum(outside.values())} ("
          + ", ".join(f"{g} {n}" for g, n in outside.items()) + f"); without an owner "
          f"{sum(1 for p in paths if p not in of)}; {len(paths)} in all")
    for p in problems:
        print("PROBLEM", p)
    print(f"{len(problems)} problems" if problems else "no problem")
    return 1 if problems else 0


# ---------------------------------------------------------------- sizes

def sizes_data(ctx: Context) -> dict:
    """Per unit its files, lines, bytes, tokens and functions; per file its functions; the halves."""
    marked = rc.data_paths(ctx.map)
    blob_sizes = ctx.git.sizes(ctx.commit)
    unit_paths = [p for p in ctx.files if ctx.of.get(p) and not ctx.of[p].startswith("outside:")]
    fns, notes = rc.outlines(ctx.git, ctx.commit, unit_paths)
    units = []
    for unit in ctx.map["units"]:
        files = []
        for path in ctx.unit_files(unit["id"]):
            data = ctx.git.blob(ctx.commit, path)
            is_data = rc.is_data(path, data, marked)
            entry = {"path": path, "lines": None if is_data else rc.line_count(data), "bytes": blob_sizes.get(path, 0),
                     "data": is_data}
            if path in fns:
                entry["functions"] = [f.to_json() for f in fns[path]]
            files.append(entry)
        text_bytes = sum(f["bytes"] for f in files if not f["data"])
        row = {"id": unit["id"], "area": unit.get("area"), "read": unit.get("read"), "files": len(files),
               "lines": sum(f["lines"] or 0 for f in files), "map_lines": unit.get("lines"),
               "bytes": sum(f["bytes"] for f in files), "tokens": rc.tokens(text_bytes),
               "functions": sum(1 for f in files for fn in f.get("functions", []) if fn["kind"] != "class"),
               "file_list": files}
        if unit.get("parts") and len(files) == 1:
            found, problems = halves(unit, fns.get(files[0]["path"], []), files[0]["lines"] or 0)
            row["parts"] = [{"id": h["id"], "path": files[0]["path"], "start": h["start"], "end": h["end"],
                             "lines": h["end"] - h["start"] + 1,
                             "functions": sum(1 for fn in fns.get(files[0]["path"], [])
                                              if fn.is_function and h["start"] <= fn.start <= h["end"])}
                            for h in found]
            notes += problems
        units.append(row)
    return {"commit": ctx.commit, "map": ctx.map_path, "bytes_per_token": rc.BYTES_PER_TOKEN, "notes": notes,
            "units": units}


def cmd_sizes(args) -> int:
    ctx = Context(args)
    out_dir = rc.private_dir(args.out) if args.out else None
    data = sizes_data(ctx)
    print(f"commit {ctx.short}: sizes of {len(data['units'])} units (tokens estimated as bytes / "
          f"{rc.BYTES_PER_TOKEN})")
    for note in data["notes"]:
        print("NOTE", note)
    rows = []
    for u in data["units"]:
        biggest = max((fn for f in u["file_list"] for fn in f.get("functions", []) if fn["kind"] != "class"),
                      key=lambda fn: fn["end"] - fn["start"], default=None)
        mark = "" if u["map_lines"] in (None, u["lines"]) else f" (map {u['map_lines']})"
        rows.append([u["id"], u["area"], u["read"], u["files"], f"{u['lines']}{mark}", u["bytes"], u["tokens"],
                     u["functions"],
                     f"{biggest['name']} {biggest['end'] - biggest['start'] + 1}" if biggest else ""])
        for h in u.get("parts", []):
            rows.append([f"  {h['id']}", "", "", 1, h["lines"], "", "", h["functions"],
                         f"{h['path']} lines {h['start']}-{h['end']}"])
    print("\n".join(rc.table(["unit", "area", "read", "files", "lines", "bytes", "tokens", "functions",
                              "largest function, lines"], rows, "lllrrrrrl")))
    differ = [u["id"] for u in data["units"] if u["map_lines"] is not None and u["map_lines"] != u["lines"]]
    print(f"lines as the map's: {len(data['units']) - len(differ)} of {len(data['units'])} units"
          + (f"; differ: {', '.join(differ)}" if differ else ""))
    if args.unit:
        for u in data["units"]:
            if u["id"] != args.unit and not any(h["id"] == args.unit for h in u.get("parts", [])):
                continue
            for f in u["file_list"]:
                print(f"\n{f['path']}: {f['lines'] if f['lines'] is not None else 'data'} lines, {f['bytes']} bytes")
                for fn in f.get("functions", []):
                    print(f"  {fn['start']:>5}-{fn['end']:<5} {fn['kind']:<8} {fn['name']}  (own {fn['own']})")
    if out_dir:
        print("written", rc.write_json(out_dir, "sizes.json", data))
    return 0


# ---------------------------------------------------------------- the ledger

KINDS = ("sweep", "unit read", "verifier", "unused", "proposal", "late read", "late places", "fix task")
STAGES = ("0", "1", "2", "3", "4", "5", "catch-up")
STATES = ("planned", "in flux", "running", "returned", "read in full", "cut", "verified", "at the gate", "decided")
LEDGER_FIELDS = ("id", "kind", "stage", "commit", "state", "agent", "model", "effort", "tokens", "stops",
                 "findings", "files")


def read_ledger(folder: str) -> List[dict]:
    path = os.path.join(folder, "ledger.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    if not isinstance(rows, list):
        raise rc.Refused(f"{path} is not a list of rows")
    return rows


def write_ledger(folder: str, rows: List[dict]) -> str:
    path = os.path.join(folder, "ledger.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)
    return path


def parse_counts(text: str) -> Dict[str, int]:
    """`A=1,B=0,confirmed=1` as a dict; refused when a part is not name=whole number."""
    out = {}
    for part in [p.strip() for p in text.split(",") if p.strip()]:
        name, sep, value = part.partition("=")
        if not sep or not value.strip().isdigit():
            raise rc.Refused(f"refused: findings are counts as A=1,B=0,confirmed=1, not {part!r}")
        out[name.strip()] = int(value)
    return out


def ledger_update(rows: List[dict], args) -> dict:
    """Adds or updates the row of `args.id` with the fields given; refuses unknown kinds, stages and states."""
    given = {}
    for name in ("kind", "stage", "commit", "state", "agent", "model", "effort"):
        value = getattr(args, name, None)
        if value is not None:
            given[name] = value
    if "kind" in given and given["kind"] not in KINDS:
        raise rc.Refused(f"refused: unknown kind {given['kind']!r} (one of: {', '.join(KINDS)})")
    if "stage" in given and str(given["stage"]) not in STAGES:
        raise rc.Refused(f"refused: unknown stage {given['stage']!r} (one of: {', '.join(STAGES)})")
    if "state" in given and given["state"] not in STATES:
        raise rc.Refused(f"refused: unknown state {given['state']!r} (one of: {', '.join(STATES)})")
    for name in ("tokens", "stops"):
        value = getattr(args, name, None)
        if value is not None:
            given[name] = value
    if getattr(args, "findings", None):
        given["findings"] = parse_counts(args.findings)
    if getattr(args, "file", None):
        given["files"] = list(args.file)
    row = next((r for r in rows if r.get("id") == args.id), None)
    if row is None:
        missing = [n for n in ("kind", "stage", "state") if n not in given]
        if missing:
            raise rc.Refused(f"refused: a new row needs {', '.join('--' + n for n in missing)}")
        row = {name: None for name in LEDGER_FIELDS}
        row.update(id=args.id, tokens=0, stops=0, findings={}, files=[])
        rows.append(row)
    if "files" in given:
        given["files"] = sorted(set(row.get("files") or []) | set(given["files"]))
    row.update(given)
    return row


def ledger_table(rows: List[dict]) -> List[str]:
    def counts(c):
        return ", ".join(f"{k} {v}" for k, v in (c or {}).items())
    return rc.table(["id", "kind", "stage", "commit", "state", "agent", "model", "effort", "tokens", "stops",
                     "findings", "files"],
                    [[r.get("id"), r.get("kind"), r.get("stage"), (r.get("commit") or "")[:10], r.get("state"),
                      r.get("agent"), r.get("model"), r.get("effort"), r.get("tokens"), r.get("stops"),
                      counts(r.get("findings")), len(r.get("files") or [])] for r in rows], "lllllllllrrl")


def cmd_ledger(args) -> int:
    folder = rc.private_dir(args.private)
    rows = read_ledger(folder)
    if args.id:
        ledger_update(rows, args)
        print("written", write_ledger(folder, rows))
    elif any(getattr(args, n, None) is not None for n in ("kind", "stage", "state", "commit", "agent", "model",
                                                           "effort", "tokens", "stops", "findings", "file")):
        raise rc.Refused("refused: a change of the ledger names its row with --id")
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    else:
        by_state: Dict[str, int] = {}
        for r in rows:
            by_state[r.get("state")] = by_state.get(r.get("state"), 0) + 1
        print(f"{len(rows)} rows: " + ", ".join(f"{s} {n}" for s, n in by_state.items()))
        print("\n".join(ledger_table(rows)))
    return 0


# ---------------------------------------------------------------- validate

FIELDS = ("id", "commit", "file", "symbol", "lines", "lens", "family", "what", "input", "consequence", "grade",
          "bites", "evidence", "known", "changes", "private", "test", "fix")
NULLABLE = ("known", "fix")
LENSES = ("reliability", "security", "performance", "development", "design")
GRADES = ("A", "B", "C")
BITES = ("public", "local", "cli", "tools")
VERDICTS = ("confirmed", "refuted", "not-checkable", "known")
RUN_ID = r"(?:late-[A-Za-z0-9]+(?:-p\d+)?|(?:SW|FL)\d+(?:p\d+)?|[A-Z]\d+[ab]?)"
FINDING_ID = re.compile(rf"^({RUN_ID})-(\d+)$")
CLAIM_ID = re.compile(rf"^({RUN_ID})-C(\d+)$")
KNOWN_ID = re.compile(r"^[KDPX]-[A-Za-z0-9][\w-]*")
COMMIT = re.compile(r"^[0-9a-f]{7,40}$")
END_UNIT = re.compile(r"^END unit=(\S+) files=(\d+) functions=(\d+)/(\d+) findings=(\d+) claims=(\d+)\s*$")
END_SWEEP = re.compile(r"^END sweep=(\S+) part=(\S+) places=(\d+)/(\d+) findings=(\d+)\s*$")
ACCOUNT_FILE = re.compile(r"^[-*\s]*`?([\w./-]+\.[A-Za-z0-9]+)`?\s*:\s*(\d+) of (\d+)\b")
# a function's line of an account: `- add_item (40-95): what could fail`, the bullet, the backticks and the range
# optional; the range may carry a word (`(30-80, class)`, `(class, 30-80)`, `(lines 40-95)`)
LINE_RANGE = r"\(\s*(?:[A-Za-z]+\s*,\s*)?(?:lines?\s+)?\d+(?:\s*[-–]\s*\d+)?(?:\s*,\s*[A-Za-z][A-Za-z ]*)?\s*\)"
ACCOUNT_FUNCTION = re.compile(r"^\s*(?P<bullet>[-*+]\s+)?`?(?P<name>[A-Za-z_$][\w$.<>]*)(?:\(\))?`?\s*"
                              rf"(?P<range>{LINE_RANGE})?\s*:\s*(?P<text>\S.*)$")
NOT_READ = re.compile(r"^[-*\s]*(?:functions )?not read\s*:\s*(.*)$", re.IGNORECASE)
NONE_READ = re.compile(r"^\W*(?:none|nothing)\b", re.IGNORECASE)  # `not read: none`, `not read: nothing; ...`
PLACE_CELL = re.compile(r"(?:^|\||:)\s*(?:[-*]\s*)?`?(?:fault\s+[\w-]+|fine\b|unclear\b)", re.IGNORECASE)
VERDICT = re.compile(r"^`?(?:fault\s+([\w-]+)|fine\b|unclear\b)", re.IGNORECASE)
ADDED = re.compile(r"^added\s*[;:,]\s*", re.IGNORECASE)  # a row the agent added: `added; fine: ...`, `added: <file> |`
SEPARATOR = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$")  # `---|---`: under a table's header
LINE_CELL = re.compile(r"^(?:|.*\d.*|\W+)$")  # a place's line: a number, or empty or a dash where it has none
LINE_ITEM = r"\d+(?:\s*[-–]\s*\d+)?"
LINES_SEGMENT = re.compile(rf"(?:(?P<file>[\w./-]*[A-Za-z_][\w./-]*(?:\.[A-Za-z0-9]+|/[\w.-]+))\s+)?"
                           rf"(?P<items>{LINE_ITEM}(?:\s*,\s*{LINE_ITEM})*)")


def _lines_ok(value) -> bool:
    """`lines`: a line (12), a range ("12-40", [12, 40]) or several ("12-40, 88-91", "12-40; 88"), and where a
    fault spans files, the other files' lines after a semicolon with the file first ("12-40; store.py 88-91").
    Lines count from 1, a range's start is not after its end. Its form only: the files and their ends are checked
    by `check_finding_files`, where `validate` knows the commit."""
    if isinstance(value, int) and value > 0:
        return True
    if isinstance(value, list) and len(value) == 2 and all(isinstance(v, int) and v > 0 for v in value):
        return value[0] <= value[1]
    if isinstance(value, str):
        for segment in value.split(";"):
            match = LINES_SEGMENT.fullmatch(segment.strip())
            if not match:
                return False
            for item in match.group("items").split(","):
                ends = [int(x) for x in re.split(r"[-–]", item)]
                if ends[0] < 1 or ends[0] > ends[-1]:
                    return False
        return True
    return False


def _line_segments(value, own: str) -> List[Tuple[str, bool, int]]:
    """(file, named after a semicolon, its last line) of each part of a `lines` value of the right form."""
    if isinstance(value, int):
        return [(own, False, value)]
    if isinstance(value, list):
        return [(own, False, value[1])]
    out = []
    for segment in value.split(";"):
        match = LINES_SEGMENT.fullmatch(segment.strip())
        top = max(int(x) for x in re.findall(r"\d+", match.group("items")))
        out.append((match.group("file") or own, bool(match.group("file")), top))
    return out


def _tracked_file(name: str, tracked: set, by_base: Dict[str, List[str]]) -> Optional[str]:
    """The tracked file a finding's file name is: its path, or the one file whose path ends with it (a base name
    `tiles.py`, a tail `readers/tiles.py`); "" where several have it; None where none."""
    name = name.strip().replace("\\", "/")
    name = name[2:] if name.startswith("./") else name
    if name in tracked:
        return name
    hits = by_base.get(name, []) if "/" not in name else [p for p in tracked if p.endswith("/" + name)]
    return hits[0] if len(hits) == 1 else ("" if hits else None)


def check_finding_files(findings: List[dict], ctx: "Context") -> List[str]:
    """`lines` against the commit (validate with an account, whose check knows the commit): every file a finding
    names, its `file` and a file after a semicolon in `lines` (by path, or by a name only one tracked file ends
    with), is a file of the commit, and no line it gives lies beyond that file's end. A name several files end with
    is not checked. Without an account `validate` checks the form of `lines` only."""
    if not any(isinstance(f, dict) and f.get("file") and f.get("lines") is not None for f in findings):
        return []
    tracked = set(ctx.files)
    by_base: Dict[str, List[str]] = {}
    for p in ctx.files:
        by_base.setdefault(p.rsplit("/", 1)[-1], []).append(p)
    out: List[str] = []
    for n, f in enumerate(findings, 1):
        if not isinstance(f, dict) or CLAIM_ID.match(str(f.get("id", ""))) or not isinstance(f.get("file"), str) \
                or not f["file"].strip() or f.get("lines") is None or not _lines_ok(f["lines"]):
            continue
        where = f"finding {n} ({f.get('id', 'no id')})"
        problems: List[str] = []
        for name, after_semicolon, top in _line_segments(f["lines"], f["file"]):
            path = _tracked_file(name, tracked, by_base)
            if path is None:
                problems.append(f"{where}: `lines` names {name}, a file the commit {ctx.short} does not have"
                                if after_semicolon else f"{where}: `file` {name} is no file of the commit {ctx.short}")
            elif path:
                data = ctx.git.blob(ctx.commit, path) or b""
                n_lines = data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)
                if top > n_lines:
                    problems.append(f"{where}: `lines` gives line {top} of {path}, which has {n_lines} lines at "
                                    f"{ctx.short}")
        out += list(dict.fromkeys(problems))  # the finding's own file once, however many parts name it
    return out


def check_finding(f: dict, n: int) -> List[str]:
    """The problems of one finding (or claim) of a findings file."""
    where = f"finding {n} ({f.get('id', 'no id')})" if isinstance(f, dict) else f"finding {n}"
    if not isinstance(f, dict):
        return [f"{where}: not an object"]
    fid = f.get("id")
    if isinstance(fid, str) and CLAIM_ID.match(fid):
        out = []
        for name in ("addressed_to", "what"):
            if not isinstance(f.get(name), str) or not f[name].strip():
                out.append(f"{where}: a claim needs `{name}`")
        grade = f.get("grade")  # left out, null or an empty text: no grade
        if grade is not None and not (isinstance(grade, str) and not grade.strip()):
            out.append(f"{where}: a claim carries no grade (leave the field out, or null)")
        return out
    out = []
    for name in FIELDS:
        if name not in f:
            out.append(f"{where}: missing field `{name}`")
        elif f[name] is None and name not in NULLABLE:
            out.append(f"{where}: `{name}` is null, the table allows null only for known and fix")
    if not isinstance(fid, str) or not FINDING_ID.match(fid):
        out.append(f"{where}: the id {fid!r} is not <sweep part or unit id>-<n> (as SW2p1-3, W1a-7, late-web-2)")
    for name in ("file", "symbol", "family", "what", "input", "consequence", "test"):
        if name in f and f[name] is not None and (not isinstance(f[name], str) or not f[name].strip()):
            out.append(f"{where}: `{name}` is not a text")
    if f.get("commit") is not None and not (isinstance(f["commit"], str) and COMMIT.match(f["commit"])):
        out.append(f"{where}: `commit` is not a commit's hash")
    if f.get("lines") is not None and not _lines_ok(f["lines"]):
        out.append(f"{where}: `lines` is not a line, a range or several (12, \"12-40\", \"12-40, 88-91\", "
                   "\"12-40; store.py 88\", [12, 40])")
    if f.get("lens") is not None:
        if f["lens"] not in LENSES:
            out.append(f"{where}: unknown lens {f['lens']!r} (one of: {', '.join(LENSES)})")
        elif f["lens"] == "design" and f.get("family") != "FL12" and not str(fid).startswith("FL12"):
            out.append(f"{where}: the lens design is only sweep FL12's")
    if f.get("grade") is not None and f["grade"] not in GRADES:
        out.append(f"{where}: wrong grade {f['grade']!r} (A, B or C)")
    if f.get("bites") is not None:
        bites = f["bites"] if isinstance(f["bites"], list) else [f["bites"]]
        if not bites or any(b not in BITES for b in bites):
            out.append(f"{where}: `bites` is not one of {', '.join(BITES)}")
    ev = f.get("evidence")
    if ev is not None and not (ev == "read-only" or (isinstance(ev, str) and re.match(r"^existing-test: \S", ev))):
        out.append(f"{where}: `evidence` is read-only or existing-test: <its id>")
    if f.get("known") is not None and not (isinstance(f["known"], str) and KNOWN_ID.match(f["known"])):
        out.append(f"{where}: `known` is null or a digest id (K-, D-, P-, X-) with what it adds")
    ch = f.get("changes")
    if ch is not None:
        if not isinstance(ch, dict):
            out.append(f"{where}: `changes` is an object of results, stored_data and pair")
        else:
            if ch.get("results") not in ("yes", "no", "unknown"):
                out.append(f"{where}: `changes.results` is yes, no or unknown")
            if ch.get("stored_data") not in ("yes", "no"):
                out.append(f"{where}: `changes.stored_data` is yes or no")
            if "pair" not in ch or not (ch["pair"] is None or (isinstance(ch["pair"], str) and ch["pair"].strip())):
                out.append(f"{where}: `changes.pair` is a pair's name or null")
    if "private" in f and not isinstance(f["private"], bool):
        out.append(f"{where}: `private` is true or false")
    if f.get("fix") is not None and (not isinstance(f["fix"], str) or not f["fix"].strip()):
        out.append(f"{where}: `fix` is a one-line sketch or null")
    if "verdict" in f and f["verdict"] not in VERDICTS:
        out.append(f"{where}: unknown verdict {f['verdict']!r} (one of: {', '.join(VERDICTS)})")
    if "verdict" in f and not (isinstance(f.get("proof"), str) and f["proof"].strip()):
        out.append(f"{where}: a verdict needs its `proof`")
    if "grade_proposed" in f and f["grade_proposed"] not in GRADES:
        out.append(f"{where}: wrong grade_proposed {f['grade_proposed']!r}")
    return out


def _match_function(name: str, fns: Sequence[rc.Fn]) -> bool:
    """Whether a name of a `not read:` list names one of these entries, by any spelling of it: the count of a
    file's names not read. Which function over 40 lines a name excuses: `_not_read_entries`."""
    name = name.strip("`").rstrip("()")
    for fn in fns:
        if fn.name == name or fn.name.endswith("." + name) or name.endswith("." + fn.name) or \
                fn.name.rsplit(".", 1)[-1] == name:
            return True
    return False


def _module_names(path: str) -> set:
    """The names a qualified name may give a file by, in front of an entry's name: its module and every tail of it
    (`shop.cart`, `cart`), and its stem (`widget` of `viewer/src/widget.ts`)."""
    stem = path.rsplit("/", 1)[-1].split(".", 1)[0]
    parts = (rc.module_name(path) or path.rsplit(".", 1)[0].replace("/", ".")).split(".")
    return {".".join(parts[i:]) for i in range(len(parts))} | {stem}


def _name_fits(name: str, path: str, fn: rc.Fn) -> bool:
    """Whether a function line's name names an entry of a file: its qualified name (`Box.grow`), a tail of it (`grow`,
    `nested.step`), or the qualified name after the file's module (`alpha.long_one`). A name whose part in front
    is no module of the entry's file (`gadget.long_one` for core/alpha.py) names code outside it."""
    return fn.name == name or fn.name.endswith("." + name) or _qualified(name, path, fn)


def _range_of(text: Optional[str]) -> Optional[Tuple[int, int]]:
    """The line range a function's line gives after its name (`(40-95)`, `(lines 40-95)`, `(30-80, class)`)."""
    numbers = [int(x) for x in re.findall(r"\d+", text or "")]
    return (numbers[0], numbers[-1]) if numbers else None


def _tie(name: str, given: Optional[Tuple[int, int]], block: Optional[str],
         entries: Sequence[Tuple[str, rc.Fn]]) -> Optional[List[Tuple[str, rc.Fn]]]:
    """The entries of the unit's files (path, entry) a function's line can be tied to; None where no entry has the
    name. The file block the line stands under (the last file line above it) picks among entries of the name where
    its file has one, else all the unit's files are looked at; a line range picks the entries whose range it is,
    else those it overlaps (the block's first). One entry: the line is that entry's; several: it could mean any of
    them; none: its range lies in no entry of the name."""
    found = [(p, fn) for p, fn in entries if _name_fits(name, p, fn)]
    if not found:
        return None
    if given:
        exact = [x for x in found if (x[1].start, x[1].end) == given]
        near = exact or [x for x in found if x[1].start <= given[1] and given[0] <= x[1].end]
        return [x for x in near if x[0] == block] or near
    return [x for x in found if x[0] == block] or found


def _entry_key(path: str, fn: rc.Fn) -> Tuple[str, str, int]:
    return path, fn.name, fn.start


def _not_read_names(text: str) -> set:
    """The names of a `not read:` line's own text, names only as in the lines under it (`_listed_names`): its text
    before the first colon (what follows a colon is a reason, `Box.grow: called from outer, long_one` names
    `Box.grow`), parenthesised text left out (`Box.grow (no caller)`), split at commas and semicolons, each piece a
    name alone. From the first piece that is more, a sentence, the text is prose and names nothing:
    `Box.grow; long_one is covered above` names `Box.grow` alone."""
    out = set()
    for piece in re.split(r"[,;]", re.sub(r"\([^()]*\)", "", text).split(":", 1)[0]):
        if not piece.strip():
            continue  # the comma at the end of a wrapped line
        name = re.fullmatch(r"\s*`?([A-Za-z_$][\w$.<>]*)`?\.?\s*", piece)
        if not name:
            break  # a sentence: the rest of the line is its prose
        out.add(name.group(1).rstrip("."))
    return out


def _listed_names(text: str) -> Optional[set]:
    """The names of a line of a `not read:` list when the line is a list of names: its text before the first colon
    (what follows a colon is a name's reason), parenthesised text left out, split at commas and semicolons, each
    piece a name alone (`Box.grow`, `` `Box.shrink` ``, `grow()`). None where a piece is more than a name: a
    sentence (`long_one calls it, ...`), which continues no list of names."""
    head = re.sub(r"\([^()]*\)", " ", text).split(":", 1)[0]
    out = set()
    for piece in re.split(r"[,;]", head):
        if not piece.strip():
            continue  # the comma at the end of a wrapped line
        name = re.fullmatch(r"\s*`?([A-Za-z_$][\w$.<>]*)`?\s*", piece)
        if not name:
            return None
        out.add(name.group(1).rstrip("."))
    return out


def _qualified(name: str, path: str, fn: rc.Fn) -> bool:
    """Whether a name gives an entry with its file's module in front (`gamma.long_one`, `core.gamma.long_one`)."""
    return name.endswith("." + fn.name) and name[:-len(fn.name) - 1] in _module_names(path)


def _not_read_entries(name: str, block: Optional[str],
                      entries: Sequence[Tuple[str, rc.Fn]]) -> List[Tuple[str, rc.Fn]]:
    """The entries (path, entry) a name of a `not read:` list stands for, as a function's line is tied to its file
    block: a bare name (`grow`, `Box.grow`) only entries of the file whose block it stands under (the last file
    line above it), never another file's; a name its module qualifies that module's entry, wherever it stands.
    Before any file line, a bare name the one entry of the unit it fits, none where it fits several."""
    found = [(p, fn) for p, fn in entries if _name_fits(name, p, fn)]
    if block is None:
        return found if len(found) == 1 else []
    return [(p, fn) for p, fn in found if p == block or _qualified(name, p, fn)]


PLACES_HEADER = ("file", "function", "line")  # the first cells of the places' own header (sweep.md, common.md)


def place_rows(lines: Sequence[str], files: Collection[str] = ()) -> Tuple[List[Tuple[str, str, Optional[tuple]]],
                                                                        List[Tuple[str, str, Optional[tuple]]]]:
    """The rows of a sweep agent's table that carry a verdict, as (line, verdict, (file, line number or None,
    function)), split into the rows of the places given and the rows the agent added (sweep.md, step 4). A row:
    `file | function | line | verdict`, in a run of late places `file | function | line | sweep | verdict`, the bars
    at its ends optional; its third cell a number (or empty or a dash); the verdict is the first cell from the fourth
    on that begins `fault <id>`, `fine` or `unclear` (a bar inside its text is kept). An added row is marked `added`
    in front of its first cell (`added: file | ...`) or of its verdict (`added; fine: ...`). A table's header (the
    line above a `---|---` line) is no row. In a second table after the rows began, whatever its header, a row
    counts only in a place's shape: a file in its first cell, a number in its third and a verdict; a summary's rows
    (`| SW2 | p1 | 3 | fine: 3 |`) are not. A file there: a slash or a file suffix; a root file without either (a
    `Taskfile`) where it is one of `files`, the files of the part's places (`--places`), or where the table's header
    is the places' own (`file | function | line | ...`) and the cell one word. Without any such row, bulleted lines
    that carry a verdict after a colon are the rows, as before (their place None)."""
    given: List[Tuple[str, str, Optional[tuple]]] = []
    added: List[Tuple[str, str, Optional[tuple]]] = []
    later = False  # a second table after the rows began: only rows of a place's shape count
    places_header = False  # the current table's header is the places' own
    for i, ln in enumerate(lines):
        if SEPARATOR.match(ln):
            later = later or bool(given or added)
            head = [c.strip(" `*").lower() for c in lines[i - 1].strip().strip("|").split("|")] if i else []
            places_header = tuple(head[:len(PLACES_HEADER)]) == PLACES_HEADER
            continue
        if i + 1 < len(lines) and SEPARATOR.match(lines[i + 1]):
            continue  # a table's header
        s = re.sub(r"^[-*+]\s+", "", ln.strip())
        mark = ADDED.match(s)
        if mark:
            s = s[mark.end():]
        cells = [c.strip() for c in s.strip().strip("|").split("|")]
        if len(cells) < 4 or not LINE_CELL.match(cells[2]):  # the third cell of a place's row is its line
            continue
        first = cells[0].strip(" `*")
        a_file = rc.is_file_name(first) or first in files or (places_header and re.fullmatch(r"[\w.-]+", first))
        if later and not (a_file and re.search(r"\d", cells[2])):
            continue  # a second table's row that is no place: a summary's
        for k in range(3, len(cells)):
            verdict = "|".join(cells[k:]).strip()
            late_mark = ADDED.match(verdict)
            if late_mark:
                verdict = verdict[late_mark.end():]
            if VERDICT.match(verdict):
                number = re.search(r"\d+", cells[2])
                place = (cells[0].strip(" `*").replace("\\", "/"), int(number.group()) if number else None,
                         cells[1].strip(" `*"))
                (added if mark or late_mark else given).append((ln, verdict, place))
                break
    if not given and not added:  # a list of bullets instead of a table
        bullets = [ln for ln in lines if re.match(r"^\s*[-*]\s", ln)]
        given = [(ln, ln, None) for ln in bullets if PLACE_CELL.search(ln)]
    return given, added


def _place_key(file: Optional[str], line, function: Optional[str]) -> tuple:
    """A place by its file and line; one without a line by its file and function."""
    if isinstance(line, int) or (isinstance(line, str) and line.strip().isdigit()):
        return file, int(line)
    return file, function or ""


def compare_places(rows: Sequence[Tuple[str, str, Optional[tuple]]], places: Sequence[dict], pid: str,
                   unjudged: int, notes: List[str]) -> List[str]:
    """The given rows of a sweep's table against the places of its part, by file and line (by file and function
    where a place has no line): a place without a row, and a row that is no place of the part (or a second row of
    one), are each named. Places without a row are a note where the closing line says that many were not judged
    (`places=<judged>/<given>`, `unjudged` the difference), else problems."""
    if any(place is None for _, _, place in rows):
        notes.append("the table's rows are bullets: not compared with the places of the part")
        return []
    want: Dict[tuple, List[dict]] = {}
    for p in places:
        want.setdefault(_place_key(p.get("file"), p.get("line"), p.get("function")), []).append(p)
    extra = []
    for ln, _, (file, line, function) in rows:
        matched = want.get(_place_key(file, line, function))
        if matched:
            matched.pop()
        else:
            extra.append(f"{file}:{line if line is not None else ''} ({function})")
    missing = [f"{p.get('file')}:{p.get('line') or ''} ({p.get('function') or 'module level'})"
               for left in want.values() for p in left]
    problems = [f"{x}: a row that is no place of {pid} (or a second row of one); a place you add is marked "
                "`added; ` before its verdict" for x in extra]
    if missing and len(missing) <= unjudged:
        notes.append(f"{len(missing)} places of {pid} without a row, as the closing line says: {', '.join(missing)}")
    else:
        problems += [f"{x}: a place of {pid} without a row in the table" for x in missing]
    return problems


def check_sweep_account(lines: Sequence[str], end: "re.Match", findings: List[dict], n_findings: int,
                        places_file: Optional[str], notes: List[str]) -> List[str]:
    """The problems of a sweep agent's table and closing line (common.md, "The form, exactly")."""
    problems: List[str] = []
    sid, part, judged, given, k = end.groups()
    judged, given, k = int(judged), int(given), int(k)
    mine = None
    if places_file:
        with open(places_file, encoding="utf-8") as f:
            listed = json.load(f)
        names = {part, f"{sid}{part}", f"{sid}p{part}"}  # part=p1 or part=1 of SW2: SW2p1; late: its id
        for p in listed.get("parts", []):
            if p.get("id") in names:
                mine = p
    rows, added = place_rows(lines, {p.get("file") for p in (mine or {}).get("places", [])
                                     if isinstance(p, dict) and isinstance(p.get("file"), str)})
    if k != n_findings:
        problems.append(f"the closing line says findings={k}, the findings file holds {n_findings}")
    if judged > given:
        problems.append(f"the closing line judges {judged} of {given} places")
    if len(rows) != judged:
        problems.append(f"the closing line says {judged} places judged, the table gives a verdict in {len(rows)} "
                        "rows" + (f" (and {len(added)} rows marked added)" if added else ""))
    if added:
        notes.append(f"{len(added)} rows marked added (sweep.md, step 4): not counted in places={judged}/{given}")
    ids = {f.get("id") for f in findings if isinstance(f, dict)}
    for _, verdict, _ in rows + added:
        for m in re.finditer(r"\bfault\s+([\w-]+)", verdict):
            if m.group(1) not in ids:
                problems.append(f"a place says fault {m.group(1)}, no finding has that id")
    if places_file:
        if mine is None:
            problems.append(f"the places file has no part {part}")
        else:
            if len(mine.get("places", [])) != given:
                problems.append(f"the closing line says {given} places given, the places file has "
                                f"{len(mine.get('places', []))}")
            problems += compare_places(rows, mine.get("places", []), mine.get("id"), max(0, given - judged), notes)
    return problems


def check_account(text: str, findings: List[dict], make_context, places_file: Optional[str],
                  late_file: Optional[str], notes: Optional[List[str]] = None) -> List[str]:
    """The problems of a read account: its closing line, its counts, and against the map and the outline
    (`make_context()` gives the repository, commit and map; called only for a unit's account). `notes` gets what
    could not be checked.

    A unit reader's account (common.md, "The form, exactly"): per file a line `<file>: <read> of <all>` (text may
    follow), `<all>` the count of review_common.counted_entries (every function, method, nested function and class
    of the outline, a class one entry; for a half the entries whose first line lies in it), the number `packet`
    prints in job.md and outline.md; one file line a file (a file given two counts twice: a problem); a line per
    function over 40 lines; `not read: <names>` or `not read: none`, the names may go on in deeper indented lines
    or, after a bare `not read:`, in bullets under it, as long as those lines are lists of names (`_listed_names`:
    `Box.shrink,`, `` - `Box.grow`: no caller ``); from a line that is a sentence on (`long_one calls it ...`) they
    are the list's prose and add no name; the `not read:` line's own text names only the names before its first
    colon, up to a piece that is a sentence (`_not_read_names`: `not read: Box.grow; long_one is covered above`
    names Box.grow); the closing line, whose `files=` counts the unit's files as job.md lists them (a data file too:
    a file without outline entries needs no line of its own). What a line is:
    - a line in a function's form, `<name>: <text>` with a bullet or a line range after the name
      (`- add_item (40-95): ...`, `Cart (120-171, class): ...`), names a function wherever it stands; a name the
      unit's outline lacks (functions and classes of its files, both halves) is a problem, unless it names a file
      (`- store.py: ...`, a slash or a file suffix, or the base name of one of the unit's files: `- Dockerfile:`);
    - a line `<Word>: <text>` without bullet and range names a function only when the outline has the name; else
      it is prose (`Summary: ...`, `Scope: ...`), wherever it stands;
    - a line indented deeper than the line in a function's form above it is that line's text: run on, or a detail
      in a bullet of its own (`  - long_one: called after it`), whatever name it starts with; it is a function's
      line only with a bullet and its line range after the name (`  - long_one (25-72): ...`), the one sign that
      leaves no doubt; every other line (headings in prose, wrapped lines) is prose.
    Which entry a function line is (`_tie`): one of the file block it stands under (the last file line above it),
    where that file has an entry of the name, else of any of the unit's files; a qualified name (`alpha.long_one`)
    only of the file it names, so a line about code outside the unit covers nothing of it; a line range picks the
    entry whose range it is, else those it overlaps. A function over 40 lines has its line when a line is tied to
    it alone, or when `not read:` names it under its own file's line (`_not_read_entries`: a bare name excuses only
    entries of the block it stands in, a qualified one its module's); a line that could mean several entries covers
    none, and where one of them is a function over 40 lines without a line, the problem names every entry it could
    mean. The count of a file's names not read takes the names of every `not read:` list, wherever it stands. A file
    line that says every entry read (`6 of 6`) and a `not read:` name that excuses one of that file's counted entries
    (`_not_read_entries`, wherever the name stands: `alpha.long_one` under another file's line too) contradict each
    other: a problem names the file and the entry (not in a read of late code, whose counts are of late code).
    """
    notes = notes if notes is not None else []
    # a closing line may stand in backticks or as a bullet
    lines = [re.sub(r"^[-*\s]*`?(END .*?)`?\s*$", r"\1", ln.rstrip()) for ln in text.splitlines()]
    ends = [ln for ln in lines if ln.startswith("END ")]
    n_findings = sum(1 for f in findings if isinstance(f, dict) and not CLAIM_ID.match(str(f.get("id", ""))))
    n_claims = len(findings) - n_findings
    if not ends:
        return ["the closing line (END unit=... or END sweep=...) is missing: the report counts as cut"]
    end = ends[-1]
    problems: List[str] = []
    unit_end, sweep_end = END_UNIT.match(end), END_SWEEP.match(end)
    if not unit_end and not sweep_end:
        return [f"the closing line does not have the form of common.md: {end!r}"]
    if sweep_end:
        sid_, part_ = sweep_end.group(1), sweep_end.group(2)
        run_id = part_ if sid_ == "late" or part_.startswith(sid_) else \
            sid_ + ("p" + part_ if part_.isdigit() else part_)
    else:
        run_id = unit_end.group(1)
    for f in findings:  # every finding and claim belongs to the run of the closing line
        m = FINDING_ID.match(str(f.get("id", ""))) or CLAIM_ID.match(str(f.get("id", ""))) \
            if isinstance(f, dict) else None
        if m and m.group(1) != run_id:
            problems.append(f"the id {f['id']} is not of the run {run_id} the closing line names")
    if sweep_end:
        return problems + check_sweep_account(lines, sweep_end, findings, n_findings, places_file, notes)
    uid, n_files, read, total, k, c = unit_end.groups()
    n_files, read, total, k, c = int(n_files), int(read), int(total), int(k), int(c)
    if k != n_findings:
        problems.append(f"the closing line says findings={k}, the findings file holds {n_findings}")
    if c != n_claims:
        problems.append(f"the closing line says claims={c}, the findings file holds {n_claims}")
    file_rows = [ACCOUNT_FILE.match(ln) for ln in lines]
    file_rows = [(m.group(1), int(m.group(2)), int(m.group(3))) for m in file_rows if m]
    if sum(r for _, r, _ in file_rows) != read or sum(a for _, _, a in file_rows) != total:
        problems.append(f"the closing line says functions={read}/{total}, the file lines sum to "
                        f"{sum(r for _, r, _ in file_rows)}/{sum(a for _, _, a in file_rows)}")
    for path, r, a in file_rows:
        if r > a:
            problems.append(f"{path}: {r} of {a} entries read")
    for path in sorted({p for p, _, _ in file_rows}):
        times = sum(1 for p, _, _ in file_rows if p == path)
        if times > 1:
            problems.append(f"{path}: {times} file lines; a file has one (the closing line's totals count it once)")
    late = uid.startswith("late-")
    try:
        ctx = make_context()
    except rc.Refused as e:
        return problems + [f"the account cannot be checked against the map: {e}"]
    base = uid[len("late-"):] if late else uid
    try:
        unit, half, files = resolve_unit(ctx, base)
    except rc.Refused as e:
        return problems + [str(e)]
    if late:  # a read of late code: its files are those with late code, each with its line
        if len(file_rows) != n_files:
            problems.append(f"the closing line says files={n_files}, the account has {len(file_rows)} file lines")
    elif n_files != len(files):
        problems.append(f"the closing line says files={n_files}, the {'half' if half else 'unit'} {base} has "
                        f"{len(files)} files (job.md lists them; a data file counts too)")
    fns, outline_notes = rc.outlines(ctx.git, ctx.commit, files)
    # a file whose outline could not be made (no Node or compiler, a file that does not parse) is not checked
    # against it: the note says so, and the account is not blamed
    unchecked = {p for p in files if rc.outline_unmade(p, outline_notes)}
    for note in outline_notes:
        notes.append(f"the outline could not be made, so these files are not checked against it: {note}")
    outline = {p: rc.counted_entries(fns.get(p, []), half) for p in files}  # what <all> counts
    every = [f for p in files for f in outline[p]]
    # the entries a line may name: the whole files, both halves (a half's reader may give the other half's a line)
    known = [(p, f) for p in files for f in fns.get(p, [])]
    named = set(path for path, _, _ in file_rows)
    for path, r, a in file_rows:
        if path not in files:
            problems.append(f"{path}: not a file of the unit {base} at {ctx.short}")
        elif not late and path not in unchecked and a != len(outline[path]):
            problems.append(f"{path}: the account counts {a} entries, the outline has {len(outline[path])} "
                            "(functions and classes, a class one entry; job.md gives the number)")
    if not late:
        for path in files:
            if outline.get(path) and path not in named:
                problems.append(f"{path}: a file of the unit with {len(outline[path])} entries is not in the account")
    bases = {p.rsplit("/", 1)[-1] for p in files}  # `- Dockerfile: read whole` names a file, not a function
    covered, could_mean = set(), []
    not_read: List[Tuple[Optional[str], str]] = []  # (the file block it stands in, a name of a `not read:` list)
    block = None  # the file whose block a line stands in: the last file line above it
    anchor = None  # the indentation of the function line whose text may run on in deeper lines
    listing = None  # [indentation, bullets go on, names go on] of a `not read:` line whose list may go on below
    for ln in lines:
        indent = len(ln) - len(ln.lstrip())
        bullet = re.match(r"\s*[-*+]\s", ln)
        file_line = ACCOUNT_FILE.match(ln)
        if not ln.strip() or ln.startswith("END ") or file_line:
            anchor = listing = None
            block = file_line.group(1) if file_line else block
            continue
        if listing is not None:
            if indent > listing[0] or (listing[1] and bullet):
                names = _listed_names(re.sub(r"^\s*[-*+]\s+", "", ln)) if listing[2] else None
                if names is None:  # a sentence: the list of names has ended, the lines from here on are its prose
                    listing[2] = False
                not_read += [(block, n) for n in names or ()]
                continue
            listing = None
        nr = NOT_READ.match(ln)
        if nr:
            anchor = None
            if not NONE_READ.match(nr.group(1)):
                not_read += [(block, n) for n in _not_read_names(nr.group(1))]
                # `not read:` alone: bullets under it give the names; its own text, where no list of names, ends it
                listing = [indent, not nr.group(1).strip(), _listed_names(nr.group(1)) is not None]
            continue
        m = ACCOUNT_FUNCTION.match(ln)
        if anchor is not None and indent > anchor and not (m and m.group("bullet") and m.group("range")):
            continue  # the function line's text run on, or a detail of it in a bullet of its own
        anchor = None
        if not m:
            continue  # prose: a heading, a wrapped line
        name, in_form = m.group("name"), bool(m.group("bullet") or m.group("range"))
        found = _tie(name, _range_of(m.group("range")), block, known)
        if found is None:  # no entry of the outline has the name
            if in_form:
                anchor = indent
                if not rc.is_file_name(name) and name not in bases and not any(p in unchecked for p in files):
                    problems.append(f"the account names the function {name}, which the map's files of {base} lack")
            continue  # else prose, `Summary: ...`
        anchor = indent
        if len(found) == 1:
            covered.add(_entry_key(*found[0]))
        elif found:
            could_mean.append((ln.strip(), found))
    long_ones = {_entry_key(p, fn): (p, fn) for p in files for fn in outline[p]
                 if fn.is_function and fn.lines > 40 and not late}
    for text, found in could_mean:  # a line that fits several entries covers none of them
        if any(_entry_key(*x) in long_ones and _entry_key(*x) not in covered for x in found):
            problems.append(f"the line {text[:80]!r} could mean " + ", ".join(
                f"{p} {fn.name} ({fn.start}-{fn.end})" for p, fn in found) + ": a function over 40 lines needs a "
                "line of its own, under its file's line or with its line range")
    excused = {_entry_key(*x) for b, n in not_read for x in _not_read_entries(n, b, known)}
    for entry, (path, fn) in long_ones.items():
        if entry not in covered and entry not in excused:
            problems.append(f"{fn.name} ({fn.lines} lines): a function over 40 lines without its line "
                            f"({path} {fn.start}-{fn.end})")
    if not late:  # a file line that says every entry read, against a `not read:` name of one of its entries
        said_all = {path: (r, a) for path, r, a in file_rows if r == a and path in files and path not in unchecked}
        counted = {_entry_key(p, fn): (p, fn) for p in said_all for fn in outline[p]}
        for entry in sorted(excused & set(counted)):
            path, fn = counted[entry]
            problems.append(f"{path}: the file line says {said_all[path][0]} of {said_all[path][1]} entries read, "
                            f"yet `not read:` names its {fn.name} ({fn.start}-{fn.end})")
    not_read_names = {n for _, n in not_read}  # the count of names per file reads them wherever they stand
    for path, r, a in file_rows:  # common.md: the names of the functions not read
        if r < a and path in files and path not in unchecked:
            listed = sum(1 for fn in outline[path] if any(_match_function(n, [fn]) for n in not_read_names))
            if listed < a - r:
                problems.append(f"{path}: {a - r} entries not read, the account names {listed} of them "
                                "(a line `not read: <names>`)")
    if late:
        if not late_file:
            problems.append("a read of late code: give --late (the JSON of `changed --picked`) to check its counts")
        else:
            with open(late_file, encoding="utf-8") as f:
                picked = json.load(f)
            rows = picked.get("units", [])
            unit_late = next((u for u in rows if u.get("id") == base), None) or \
                next((u for u in rows if u.get("id") == unit["id"]), None)  # a half's own row first
            if unit_late is None:
                problems.append(f"the late code of `changed --picked` has no unit {base}")
            else:
                want = len(unit_late.get("late", []))
                if unit_late.get("whole"):
                    want = len(every)  # read whole: the count of a unit read
                if total != want:
                    problems.append(f"the closing line counts {total} late functions and blocks, `changed --picked` "
                                    f"lists {want}")
    return problems


def cmd_validate(args) -> int:
    try:
        with open(args.findings, encoding="utf-8") as f:
            findings = json.load(f)
    except (OSError, ValueError) as e:
        print(f"PROBLEM the findings file cannot be read: {e}")
        return 1
    problems: List[str] = []
    if not isinstance(findings, list):
        print("PROBLEM the findings file is not a list of findings")
        return 1
    for n, f in enumerate(findings, 1):
        problems += check_finding(f, n)
    ids = [f.get("id") for f in findings if isinstance(f, dict)]
    for fid in sorted({i for i in ids if ids.count(i) > 1 and i is not None}):
        problems.append(f"the id {fid} is given twice")
    prefixes = set()
    for fid in ids:
        m = FINDING_ID.match(str(fid)) or CLAIM_ID.match(str(fid))
        if m:
            prefixes.add(m.group(1))
    if len(prefixes) > 1:
        problems.append(f"the ids name several runs: {sorted(prefixes)}")
    if args.account:
        with open(args.account, encoding="utf-8") as f:
            account = f.read()
        if not args.commit:
            commits = {f.get("commit") for f in findings if isinstance(f, dict) and f.get("commit")}
            if len(commits) == 1:
                args.commit = commits.pop()
        notes: List[str] = []
        made: Dict[str, object] = {}

        def context() -> Context:  # made once: the account's check and the findings' files share it
            if "ctx" not in made:
                try:
                    made["ctx"] = Context(args)
                except rc.Refused as e:
                    made["ctx"] = e
            if isinstance(made["ctx"], rc.Refused):
                raise made["ctx"]
            return made["ctx"]
        problems += check_account(account, findings, context, args.places, args.late, notes)
        try:
            problems += check_finding_files(findings, context())
        except rc.Refused as e:
            notes.append(f"the findings' files and lines are not checked against the commit: {e}")
        for note in notes:
            print("NOTE", note)
    for p in problems:
        print("PROBLEM", p)
    print(f"{len(findings)} findings and claims; " + (f"{len(problems)} problems" if problems else "no problem"))
    return 1 if problems else 0


# ---------------------------------------------------------------- the command line

def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = p.add_subparsers(dest="command", required=True)

    def add(name, help_text, commit=True):
        sub = commands.add_parser(name, help=help_text, description=help_text)
        sub.add_argument("--repo", default=None, help="the repository (default: that of the current folder)")
        sub.add_argument("--map", default=None, help="the unit map (default: docs/code-review/units.json of the "
                                                     "repository's working tree)")
        if commit:
            sub.add_argument("--commit", default=None, help="the commit whose files are read (default HEAD)")
        return sub

    add("check", "every tracked file of the commit in exactly one unit or group of the map")
    s = add("sizes", "per unit files, lines, bytes, tokens; per file functions")
    s.add_argument("--unit", help="print the functions of this unit's (or half's) files")
    s.add_argument("--out", help="write sizes.json into this folder (outside the tracked tree)")
    v = add("validate", "a findings file and its read account")
    v.add_argument("findings", help="the findings file (a JSON list)")
    v.add_argument("--account", help="the read account's text file")
    v.add_argument("--places", help="for a sweep's account: the JSON of `places` (its parts' places)")
    v.add_argument("--late", help="for a read of late code: the JSON of `changed --picked`")
    led = add("ledger", "adds or updates a row of ledger.json; prints the table", commit=False)
    led.add_argument("--private", required=True, help="the private folder that holds ledger.json")
    led.add_argument("--id", help="the row to add or update (SW2p1, W1a, V-web, late-W2a, ...)")
    led.add_argument("--kind", help=", ".join(KINDS))
    led.add_argument("--stage", help=", ".join(STAGES))
    led.add_argument("--state", help=", ".join(STATES))
    led.add_argument("--commit", help="the snapshot's commit")
    for name in ("agent", "model", "effort"):
        led.add_argument("--" + name)
    led.add_argument("--tokens", type=int)
    led.add_argument("--stops", type=int)
    led.add_argument("--findings", help="counts by grade and verdict: A=1,B=2,C=5,confirmed=1")
    led.add_argument("--file", action="append", help="a path of its findings, account, card or verdicts (repeat)")
    led.add_argument("--json", action="store_true", help="print the rows as JSON")
    import review_changed
    import review_measures
    import review_places
    review_measures.add_parsers(add)
    review_places.add_parsers(add)
    review_changed.add_parsers(add)
    return p


COMMANDS = {"check": cmd_check, "sizes": cmd_sizes, "validate": cmd_validate, "ledger": cmd_ledger}


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parser().parse_args(argv)
    run = COMMANDS.get(args.command) or args.run
    try:
        return run(args)
    except rc.Refused as e:
        print(str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # UTF-8 when redirected
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
