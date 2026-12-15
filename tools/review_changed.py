"""The catch-up of the code review (docs/code-review/spec.md, section 3.13): the command `changed` of
tools/review_units.py, the late places of `places --since`, and the late parts of `packet`. Standard library only.

**changed --since C [--commit D] [--without A,B] [--picked A,B]** lists every commit of `main`'s first-parent
history after C up to D (default HEAD), without those named and without the programme's fix tasks (the ledger's
rows of kind `fix task`, by their commit); a commit that touches the programme's own files (tools/review_*.py,
docs/code-review/) is marked as its own. Each commit: its changed code in the units (functions and blocks, their
lines, by unit), its places per sweep, and a rough cost by section 10's rule (an estimate). With `--picked`: the
pick as a whole, per unit (a half by its own lines) the late functions and blocks with the share of its lines that
are late, the late places per area and sweep, and the cost. `--out DIR` writes changed.json (the packet and
`validate --late` read it) and changed.md.

What counts (section 3.13, the specification's proposal):
- **Changed, by function.** A function, a method or a nested function is compared by its own lines (without the
  functions nested in it, so a changed nested function does not change the one around it); the statements of a
  module or of a class outside any function are one block each. Lines are compared stripped of their indentation,
  blank lines left out. Python by `ast`, the viewer by the TypeScript compiler (review_common's outline); any other
  file by its changed lines, each run of them widened to the block between blank lines around it.
- **Moves.** A function that moved, or was renamed, with its body as it was (the lines after the one naming it)
  is no change. One that moved and changed is compared with what it was where it stood: its old body, found by its
  name in the files the commits changed.
- **Against what.** At the catch-up commit D, a unit's code is compared with its text at the commit the ledger
  (`--private DIR`, ledger.json) holds for the unit's read (a row of the unit or its halves), else at C; a sweep's
  places with the commit of the sweep's run in the ledger, else C. Code that did not exist then is changed.
- **Late** is changed code that a picked commit changed: a line `git blame --first-parent` at D gives to a picked
  commit, or a function or block whose text the picked commit's own diff changed. The share of a unit is the late
  lines (lines a picked commit added or changed, by blame) over the unit's lines at D; above about a third
  (`--whole-share`, 0.33) the unit is read whole again.
- **Places.** A place is late when the function or block holding it is late; for SW1 a bullet whose text changed or
  that names a file with late code; FL12 is left out; the chain sweeps need their chains (`--chain-dir DIR`:
  `<sweep>.json` or `<sweep>.md`). Places added by hand to a sweep's list: `<private>/places/<sweep>-added.json`.
- **The cost** (an estimate, section 10): one read run per unit that was read and holds late code (the whole unit
  again when above the share), one run of late places per area per `--per-run` places (review_common's
  LATE_PER_RUN, 150, as the pilot measured: a sweep's run judged about 150 places; gate 1, item 39), one more per
  sweep that keeps a run of its own (at least half of `--per-run`, so 75 by default), two for unused code, one
  verifier. `packet late-<area>` cuts an area's late places into runs by its own `--per-run`, LATE_PER_RUN when
  not given.
- **The packets.** A read of late code (`late-<unit>`) gets late.md, and the digest and the leads as a unit's packet;
  a run of late places (`late-<area>`, `late-<area>-p<k>`, `late-<sweep>`) gets places.md, and the digest and the
  leads as a sweep's part (tools/review_places.py; the user, 2026-12-15: "Same as a sweep part"); a tool server's
  place keeps its kind in an area's run, so its whole file's leads ride along.
"""

import difflib
import json
import math
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import review_common as rc  # noqa: E402
import review_places as rp  # noqa: E402

READ_STATES = ("returned", "read in full", "verified", "at the gate", "decided")
OWN_LISTED = ("removal", "refactor")  # ids of the ledger's fix-task rows that are listed as the programme's own
OWN_PATHS = ("docs/code-review/",)
OWN_TOOLS = re.compile(r"^tools/review_\w+\.py$")
LATE_PER_RUN = rc.LATE_PER_RUN  # late places one run judges (review_common: `packet late-<area>` uses it too)


# ---------------------------------------------------------------- blocks of a file

@dataclass
class Block:
    """A function, a class's or a module's own statements, or a run of lines of a file without functions."""
    name: str
    kind: str  # function, class, module, lines
    start: int
    end: int
    lines: List[int] = field(default_factory=list)  # its own line numbers
    norm: Tuple[str, ...] = ()
    body: Tuple[str, ...] = ()

    def to_json(self) -> dict:
        return {"name": self.name, "kind": self.kind, "start": self.start, "end": self.end, "lines": len(self.lines)}


def blocks_of(text: str, fns: Optional[List[rc.Fn]]) -> Dict[str, Block]:
    """{name: Block} of a file: its functions, classes and module statements; None outline: no blocks (lines).
    A qualified name that repeats in the file (a property's getter and setter, two same-named arrows) gets `#2`,
    `#3` by order after the first, so each keeps its own lines."""
    if fns is None:
        return {}
    src = text.splitlines()
    out: Dict[str, Block] = {}
    covered = set()
    seen: Dict[str, int] = defaultdict(int)
    for fn in fns:
        if not fn.parent:
            covered.update(range(fn.start, fn.end + 1))
        own = set(range(fn.start, fn.end + 1))
        for s, e in fn.children:
            own -= set(range(s, e + 1))
        numbers = sorted(own)
        name = fn.name if fn.is_function else f"class {fn.name}"
        seen[name] += 1
        if seen[name] > 1:
            name = f"{name}#{seen[name]}"
        out[name] = _block(name, "function" if fn.is_function else "class", fn.start, fn.end, numbers, src,
                           fn.name.rsplit(".", 1)[-1])
    module = [n for n in range(1, len(src) + 1) if n not in covered]
    out["<module>"] = _block("<module>", "module", 1, len(src), module, src, None)
    return out


def base_name(name: str) -> str:
    """A block's name without the `#k` of a repeated name."""
    return re.sub(r"#\d+$", "", name)


def _block(name, kind, start, end, numbers, src, short) -> Block:
    """A block's own non-blank lines, each with its indentation relative to the block's first line (so a statement
    that changes its depth inside the block is a change, and a block moved whole to another depth is not), and its
    body for the move check: the same lines with the function's own name in its `def` line made anonymous (so
    changed parameters, defaults or decorators are a change, and a rename alone is not)."""
    raw = [src[n - 1].rstrip() if n - 1 < len(src) else "" for n in numbers]
    kept = [(n, t) for n, t in zip(numbers, raw) if t.strip()]
    depth = lambda t: len(t) - len(t.lstrip())  # noqa: E731
    first = depth(kept[0][1]) if kept else 0
    norm = tuple(" " * max(0, depth(t) - first) + t.strip() for _, t in kept)
    body = norm
    if short:
        for i, t in enumerate(norm):
            if re.search(rf"\b{re.escape(short)}\b", t):
                body = norm[:i] + (re.sub(rf"\b{re.escape(short)}\b", "\0", t, count=1),) + norm[i + 1:]
                break
    return Block(name, kind, start, end, [n for n, _ in kept], norm, body)


def line_blocks(old: Optional[str], new: str) -> List[Block]:
    """The changed lines of a file without functions, each run widened to the block between blank lines."""
    a = (old or "").splitlines()
    b = new.splitlines()
    changed = set()
    for tag, _, _, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag in ("replace", "insert"):
            changed.update(range(j1 + 1, j2 + 1))
        elif tag == "delete" and b:
            changed.add(min(j1 + 1, len(b)))
    out = []
    for n in sorted(changed):
        if out and out[-1].start <= n <= out[-1].end:
            out[-1].lines.append(n)
            continue
        s = n
        while s > 1 and b[s - 2].strip():
            s -= 1
        e = n
        while e < len(b) and b[e].strip():
            e += 1
        out.append(Block(f"lines {s}-{e}", "lines", s, e, [n]))
    return out


@dataclass
class Change:
    path: str
    block: Block
    how: str  # new, changed
    changed_lines: List[int] = field(default_factory=list)


def compare(path: str, old: Optional[str], new: Optional[str], old_blocks: Optional[Dict[str, Block]],
            new_blocks: Optional[Dict[str, Block]], moved: Dict[Tuple[str, ...], str],
            by_name: Dict[str, List[Block]]) -> List[Change]:
    """The changed blocks of a file at the new commit against the old. `moved`: bodies of the old files (a body as
    it was is no change); `by_name`: old blocks by their short name in the changed files (a moved and changed
    function is compared with what it was)."""
    if new is None:
        return []
    if new_blocks is None or (old is not None and old_blocks is None):
        return [Change(path, b, "changed" if old is not None else "new", list(b.lines))
                for b in line_blocks(old, new)]
    out = []
    partner = pair_blocks(old_blocks or {}, new_blocks)
    for name, block in new_blocks.items():
        before = partner.get(name)
        if before is not None:
            if before.norm == block.norm:
                continue
            out.append(Change(path, block, "changed", _diff_lines(before, block)))
            continue
        if block.kind == "function" and block.body and block.body in moved:
            continue  # moved or renamed with its body as it was
        if block.kind == "module" and not block.norm:
            continue
        short = base_name(name).rsplit(".", 1)[-1]
        earlier = next((b for b in by_name.get(short, []) if b.kind == block.kind), None)
        if earlier is not None:
            out.append(Change(path, block, "changed", _diff_lines(earlier, block)))
        else:
            out.append(Change(path, block, "new", list(block.lines)))
    return out


def pair_blocks(old_blocks: Dict[str, Block], new_blocks: Dict[str, Block]) -> Dict[str, Optional[Block]]:
    """{new block's name: the old block it is compared with}. A name that repeats in a file (`x`, `x#2`) is paired
    by the blocks' text first, so an unchanged one keeps its partner when another of its name is inserted before
    it, then by order."""
    old_groups: Dict[str, List[str]] = defaultdict(list)
    new_groups: Dict[str, List[str]] = defaultdict(list)
    for name in old_blocks:
        old_groups[base_name(name)].append(name)
    for name in new_blocks:
        new_groups[base_name(name)].append(name)
    out: Dict[str, Optional[Block]] = {}
    for base, names in new_groups.items():
        free = list(old_groups.get(base, []))
        if len(names) == 1 and len(free) <= 1:
            out[names[0]] = old_blocks[free[0]] if free else None
            continue
        for name in names:
            same = next((o for o in free if old_blocks[o].norm == new_blocks[name].norm), None)
            if same is not None:
                out[name] = old_blocks[same]
                free.remove(same)
        for name in names:
            if name not in out:
                out[name] = old_blocks[free.pop(0)] if free else None
    return out


def _diff_lines(old: Block, new: Block) -> List[int]:
    """The new block's own lines that are added or changed against the old block."""
    out = []
    old_texts = list(old.norm)
    new_pairs = [(n, t) for n, t in zip(new.lines, new.norm)]
    matcher = difflib.SequenceMatcher(None, old_texts, [t for _, t in new_pairs], autojunk=False)
    for tag, _, _, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "insert"):
            out += [new_pairs[j][0] for j in range(j1, j2)]
    return out


class Differ:
    """Compares files between two commits block by block, with the outlines made in one batch."""

    def __init__(self, git: rc.Git):
        self.git = git

    def changes(self, old_commit: Optional[str], new_commit: str, paths: Sequence[str],
                pool_paths: Optional[Sequence[str]] = None) -> Tuple[List[Change], List[str]]:
        old_texts = {p: (self.git.text(old_commit, p) if old_commit else None) for p in paths}
        pool_paths = sorted(set(pool_paths or paths))
        new_texts = {p: self.git.text(new_commit, p) for p in set(paths) | set(pool_paths)}
        pool_texts = {p: (self.git.text(old_commit, p) if old_commit else None) for p in pool_paths}
        notes = []
        ts_in = {}
        for p in set(paths) | set(pool_paths):
            if rc.is_viewer_code(p):
                if pool_texts.get(p) is not None or old_texts.get(p) is not None:
                    ts_in["a/" + p] = pool_texts.get(p) if pool_texts.get(p) is not None else old_texts[p]
                if new_texts.get(p) is not None:
                    ts_in["b/" + p] = new_texts[p]
        ts_out, note = rc.ts_outlines(self.git.top, ts_in) if ts_in else ({}, None)
        if note:
            notes.append(note)

        def outline(side: str, p: str, text: Optional[str]):
            if text is None:
                return None
            if p.endswith(".py"):
                fns, problem = rc.python_outline(text)
                return None if problem else fns
            if rc.is_viewer_code(p):
                got = ts_out.get(f"{side}/{p}")
                return got if got else None
            return None

        old_blocks = {p: blocks_of(t, outline("a", p, t)) if outline("a", p, t) is not None else None
                      for p, t in {**pool_texts, **old_texts}.items()}
        new_all = {}
        for p in set(paths) | set(pool_paths):
            new = new_texts[p]
            fns = outline("b", p, new)
            new_all[p] = blocks_of(new, fns) if new is not None and fns is not None else None
        # only a function gone from where it stood can have moved: its body as it was is a move (no change), and
        # its name is what a moved and changed function is compared with; a new copy of a body, or a new function
        # whose name another one still standing has, is new code
        moved: Dict[Tuple[str, ...], str] = {}
        by_name: Dict[str, List[Block]] = defaultdict(list)
        for p, blocks in old_blocks.items():
            for b in (blocks or {}).values():
                gone = new_texts.get(p) is None or (new_all.get(p) is not None and b.name not in new_all[p])
                if not gone:
                    continue
                if b.kind == "function" and b.body:
                    moved.setdefault(b.body, p)
                by_name[base_name(b.name).rsplit(".", 1)[-1]].append(b)
        out = []
        for p in paths:
            out += compare(p, old_texts[p], new_texts[p], old_blocks.get(p), new_all.get(p), moved, by_name)
        return out, notes


# ---------------------------------------------------------------- history, ledger, blame

def first_parent_range(git: rc.Git, since: str, until: str) -> List[Tuple[str, str]]:
    """(sha, subject) of the first-parent commits after `since` up to `until`, oldest first."""
    out = git.run("log", "--first-parent", "--reverse", "--format=%H%x09%s", f"{since}..{until}")
    return [tuple(line.split("\t", 1)) for line in out.splitlines() if line.strip()]


def changed_files(git: rc.Git, old: str, new: str) -> List[str]:
    out = git.run("diff", "--name-only", "--no-renames", "-z", old, new)
    return [p for p in out.split("\0") if p]


def commits_of(git: rc.Git, text: Optional[str]) -> List[str]:
    return [git.resolve(c.strip()) for c in (text or "").split(",") if c.strip()]


def ledger_rows(private: Optional[str]) -> List[dict]:
    if not private:
        return []
    path = os.path.join(private, "ledger.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    return rows if isinstance(rows, list) else []


def read_commit(rows: Sequence[dict], ids: Sequence[str], kinds: Sequence[str]) -> Optional[str]:
    """The commit of the newest read of these ids in the ledger (rows in order), or None."""
    found = None
    for r in rows:
        if r.get("id") in ids and r.get("kind") in kinds and r.get("state") in READ_STATES and r.get("commit"):
            found = r["commit"]
    return found


def blame(git: rc.Git, commit: str, path: str) -> Dict[int, str]:
    """{line: the first-parent commit that gave the line its text at `commit`}."""
    out = git.run("blame", "--first-parent", "--porcelain", commit, "--", path, check=False)
    lines, current = {}, None
    for line in out.split("\n"):
        m = re.match(r"^([0-9a-f]{40}) \d+ (\d+)", line)
        if m:
            current = (m.group(1), int(m.group(2)))
        elif line.startswith("\t") and current:
            lines[current[1]] = current[0]
    return lines


# ---------------------------------------------------------------- the catch-up

class CatchUp:
    """The units, the map and the ledger of one catch-up computation."""

    def __init__(self, git: rc.Git, commit: str, unit_map: dict, since: str, private: Optional[str]):
        self.git, self.commit, self.map, self.since = git, commit, unit_map, since
        self.files = git.files(commit)
        self.of, _ = rc.owners(unit_map, self.files)
        self.ledger = ledger_rows(private)
        self.private = private
        self.differ = Differ(git)
        self.marked = rc.data_paths(unit_map)
        self.notes: List[str] = []

    def unit_files(self, uid: str) -> List[str]:
        return [p for p in self.files if self.of.get(p) == uid]

    def halves(self, unit: dict) -> List[dict]:
        import review_units
        files = self.unit_files(unit["id"])
        if not unit.get("parts") or len(files) != 1:
            return []
        fns, _ = rc.outlines(self.git, self.commit, files)
        found, _ = review_units.halves(unit, fns.get(files[0], []), rc.line_count(self.git.blob(self.commit,
                                                                                                files[0])))
        return found

    def base_of(self, unit: dict, half: Optional[str] = None) -> Tuple[str, bool]:
        """The commit a unit's (or one half's) code is compared with, and whether the ledger holds a read of it.
        A half goes by its own row (or a read of the whole unit); the whole unit, read as two halves, counts as
        read only when both halves were, and is then compared with the older of their commits."""
        kinds = ("unit read", "late read")
        if half:
            found = read_commit(self.ledger, [half, unit["id"]], kinds)
            return (self.git.resolve(found), True) if found else (self.since, False)
        found = read_commit(self.ledger, [unit["id"]], kinds)
        if found:
            return self.git.resolve(found), True
        halves = [t.split(",", 1)[0].strip() for t in unit.get("parts") or []]
        commits = [read_commit(self.ledger, [h], kinds) for h in halves]
        if halves and all(commits):
            return self.oldest([self.git.resolve(c) for c in commits]), True
        return self.since, False

    def oldest(self, commits: Sequence[str]) -> str:
        """The commit of the earliest time among these (the one with the most code changed since)."""
        return min(commits, key=lambda c: int(self.git.run("log", "-1", "--format=%ct", c).strip() or 0))

    def own_diff(self, picked: Sequence[str]) -> Dict[str, Set[Tuple[str, str]]]:
        """What each picked commit's own diff changed, (file, block) by commit."""
        key = tuple(picked)
        if getattr(self, "_own_key", None) != key:
            self._own_key, self._own = key, defaultdict(set)
            for sha in picked:
                parent = self.git.run("rev-parse", f"{sha}^1", check=False).strip() or None
                paths = [p for p in changed_files(self.git, parent, sha) if self.of.get(p)] if parent else []
                changes, _ = self.differ.changes(parent, sha, paths)
                for c in changes:
                    self._own[sha].add((c.path, c.block.name))
        return self._own

    def late_of(self, changes: Sequence["Change"], picked: Sequence[str]) -> Tuple[List[dict], Set[Tuple[str, int]]]:
        """The late ones of the changed blocks: a line blamed to a picked commit, or a block a picked commit's own
        diff changed; and the late lines as (file, line)."""
        picked_set, own = set(picked), self.own_diff(picked)
        late, late_lines = [], set()
        blames: Dict[str, Dict[int, str]] = {}
        for c in changes:
            if picked_set and c.path not in blames:
                blames[c.path] = blame(self.git, self.commit, c.path)
            blamed = blames.get(c.path, {})
            mine = [n for n in c.changed_lines if blamed.get(n) in picked_set]
            if mine or any((c.path, c.block.name) in own[s] for s in picked):
                late.append({"file": c.path, **c.block.to_json(), "how": c.how, "late_lines": len(mine),
                             "at": mine or c.changed_lines})
                late_lines.update((c.path, n) for n in mine)
        return late, late_lines

    def since_base(self, base: str, picked: Sequence[str]) -> Tuple[Set[Tuple[str, str]], Dict[Tuple[str, str], dict]]:
        """All code of the units changed between a base and the commit, and its late part, by (file, block)."""
        cache = self.__dict__.setdefault("_since", {})
        if (base, tuple(picked)) not in cache:
            all_changed = changed_files(self.git, base, self.commit)
            touched = [p for p in all_changed if self.of.get(p) and not self.of[p].startswith("outside:")]
            pool = [p for p in all_changed if p.endswith(rc.TS_SUFFIXES + (".py",))]
            changes, _ = self.differ.changes(base, self.commit, touched, pool) if touched else ([], [])
            late, _ = self.late_of(changes, picked)
            cache[(base, tuple(picked))] = ({(c.path, c.block.name) for c in changes},
                                            {(x["file"], x["name"]): x for x in late})
        return cache[(base, tuple(picked))]

    def part_bases(self, sweep: str) -> Dict[str, str]:
        """{part id: the commit that part ran at} of the ledger's rows of a sweep."""
        ids = {r.get("id") for r in self.ledger if r.get("id") == sweep or re.fullmatch(
            rf"{re.escape(sweep)}p\d+", str(r.get("id", "")))}
        out = {}
        for pid in sorted(ids):
            found = read_commit(self.ledger, [pid], ("sweep",))
            if found:
                out[pid] = self.git.resolve(found)
        return out

    def sweep_base(self, sweep: str) -> str:
        """The commit a place that cannot be tied to a part is compared with: the oldest run of the sweep (more
        late places, never fewer), else the start."""
        bases = self.part_bases(sweep)
        return self.oldest(list(bases.values())) if bases else self.since

    def part_of(self, sweep: str) -> Dict[Tuple[str, str], Set[str]]:
        """{(file, function) and (file, line): the parts that hold it} from the sweep's stored list,
        `<private>/places/<sweep>.json`, when that list is the one the ledger's runs used: its commit is one of the
        sweep's run commits and it has every part the ledger names. Else none, and a note says so (every place is
        then compared with the sweep's oldest run)."""
        stored = rp._read_json(os.path.join(self.private, "places", f"{sweep}.json")) if self.private else None
        bases = self.part_bases(sweep)
        if not stored or not bases:
            return {}
        parts = {part.get("id") for part in stored.get("parts", [])}
        try:
            made_at = self.git.resolve(str(stored.get("commit", "")))
        except rc.Refused:
            made_at = None
        if made_at not in set(bases.values()) or not set(bases) <= parts:
            self.notes.append(f"{sweep}: the stored list of places (places/{sweep}.json, made at "
                              f"{str(stored.get('commit', '?'))[:10]}, parts {', '.join(sorted(map(str, parts)))}) "
                              f"is not the one the ledger's runs used (at {', '.join(sorted(b[:10] for b in set(bases.values())))}, "
                              f"parts {', '.join(sorted(bases))}): every place is compared with the sweep's oldest "
                              "run")
            return {}
        out: Dict[Tuple[str, str], Set[str]] = defaultdict(set)
        for part in stored.get("parts", []):
            for p in part.get("places", []):
                out[(p.get("file"), p.get("function") or f"line {p.get('line')}")].add(part.get("id"))
                out[(p.get("file"), f"line {p.get('line')}")].add(part.get("id"))
        return out

    def unit_changes(self, picked: Sequence[str]) -> List[dict]:
        """Per unit (and half): its changed and late blocks at the commit, with the share of late lines."""
        rows = []
        for unit in self.map["units"]:
            files = self.unit_files(unit["id"])
            if not files:
                continue
            base, was_read = self.base_of(unit)
            touched = [p for p in changed_files(self.git, base, self.commit) if p in files]
            pool = [p for p in changed_files(self.git, base, self.commit) if p.endswith(rc.TS_SUFFIXES + (".py",))]
            changes, notes = self.differ.changes(base, self.commit, touched, pool) if touched else ([], [])
            late, late_lines = self.late_of(changes, picked)
            total = sum(rc.line_count(self.git.blob(self.commit, p)) for p in files
                        if not rc.is_data(p, self.git.blob(self.commit, p), self.marked))
            new_unit = all(self.git.info(self.since, p) is None for p in files)
            row = {"id": unit["id"], "area": unit.get("area"), "read": unit.get("read"), "base": base,
                   "read_before": was_read, "new_unit": new_unit, "lines": total,
                   "changed": [{"file": c.path, **c.block.to_json(), "how": c.how,
                                "changed_lines": len(c.changed_lines), "at": c.changed_lines} for c in changes],
                   "late": late, "late_lines": len(late_lines), "notes": notes}
            row["share"] = round(len(late_lines) / total, 3) if total else 0.0
            rows.append(row)
            for half in self.halves(unit):
                # each half by its own read (section 3.13: "the share and the read are each half's")
                h_base, h_read = self.base_of(unit, half["id"])
                if h_base == base:
                    h_changes, h_late_all, h_late_lines = row["changed"], late, late_lines
                else:
                    cs, _ = self.differ.changes(h_base, self.commit, [p for p in changed_files(
                        self.git, h_base, self.commit) if p in files], [p for p in changed_files(
                        self.git, h_base, self.commit) if p.endswith(rc.TS_SUFFIXES + (".py",))])
                    h_late_all, h_late_lines = self.late_of(cs, picked)
                    h_changes = [{"file": c.path, **c.block.to_json(), "how": c.how,
                                  "changed_lines": len(c.changed_lines), "at": c.changed_lines} for c in cs]
                # a block goes to the half that holds its changed lines (a module's block can span both)
                inside = lambda item: any(half["start"] <= n <= half["end"]  # noqa: E731
                                          for n in (item.get("at") or [item["start"]]))
                h_late = [x for x in h_late_all if inside(x)]
                h_lines = sum(1 for path, n in h_late_lines if half["start"] <= n <= half["end"])
                n = half["end"] - half["start"] + 1
                rows.append({"id": half["id"], "half_of": unit["id"], "area": unit.get("area"),
                             "read": unit.get("read"), "base": h_base, "read_before": h_read,
                             "new_unit": new_unit, "lines": n,
                             "range": [half["start"], half["end"]],
                             "changed": [x for x in h_changes if inside(x)], "late": h_late,
                             "late_lines": h_lines, "share": round(h_lines / n, 3) if n else 0.0, "notes": []})
        return rows

    def late_places(self, sweep: str, picked: Sequence[str], chain: Optional[str]) -> List[dict]:
        """The late places of one sweep at the commit: changed since the commit the sweep ran at (the ledger's,
        else the start) and changed by a picked commit."""
        if sweep in rp.MEASURED_SWEEPS:
            return []
        if sweep in rp.CHAIN_SWEEPS and not chain:
            return []
        bases, oldest = self.part_bases(sweep), self.sweep_base(sweep)
        tied = self.part_of(sweep)
        late_by: Dict[str, Set[Tuple[str, str]]] = {}

        def late_since(b: str) -> Set[Tuple[str, str]]:
            if b not in late_by:
                _, index = self.since_base(b, picked)
                late_by[b] = set(index) | {(f, base_name(n)) for f, n in index}
            return late_by[b]

        base = oldest
        late = late_since(oldest)
        rules_changed = rule_texts_changed(self.git, base, self.commit) if sweep == "SW1" else set()
        places, _ = rp.find_places(self.git, self.commit, self.map, sweep, self.files, chain=chain)
        added = rp._read_json(os.path.join(self.private, "places", f"{sweep}-added.json")) if self.private else None
        for r in added if isinstance(added, list) else []:
            places.append({**r, "what": r.get("what", "added by hand")})
        late_files = {path for path, _ in late}
        rules = {r.name: r for r in rc.rules_at(self.git, self.commit, self.files)} if sweep == "SW1" else {}
        in_unit = lambda f: bool(self.of.get(f)) and not self.of[f].startswith("outside:")  # noqa: E731
        out = []
        for p in places:
            area_file = p["file"]
            # the commit of the part that holds the place (of two parts, the older run), else the sweep's oldest run
            held = tied.get((p["file"], p.get("function") or f"line {p.get('line')}")) or \
                tied.get((p["file"], f"line {p.get('line')}")) or set()
            runs = [bases[h] for h in held if h in bases]
            base = self.oldest(runs) if runs else oldest
            part = next((h for h in sorted(held) if bases.get(h) == base), None)
            late = late_since(base)
            late_files = {path for path, _ in late}
            if sweep == "SW1":
                named = rc.named_files(p.get("what", ""), self.files)
                # the area whose code the bullet names first; else the first code its rule's paths: match
                candidates = [f for f in named if in_unit(f)]
                if not candidates and p.get("rule") in rules:
                    candidates = [f for f in self.files if in_unit(f) and rules[p["rule"]].matches(f)][:1]
                area_file = candidates[0] if candidates else p["file"]
                hit = p["what"] in rules_changed or late_files & set(named)
            elif sweep == "FL7":
                hit = p["file"] in late_files
            else:
                hit = (p["file"], p.get("function") or "<module>") in late
            if hit:  # an area of the map; a file outside the units goes by its group's name (no colon: an id)
                out.append({**p, "area": rc.area_of(self.map, self.of.get(area_file)).split(":")[-1],
                            "compared_with": base, "part": part})
        return out


def rule_texts_changed(git: rc.Git, since: str, commit: str) -> Set[str]:
    old = {r.name: set(t[:120] for _, t in r.bullets) for r in rc.rules_at(git, since)}
    out = set()
    for r in rc.rules_at(git, commit):
        for _, t in r.bullets:
            if t[:120] not in old.get(r.name, set()):
                out.add(t[:120])
    return out


def cost(units: Sequence[dict], places: Dict[str, List[dict]], per_run: int, whole_share: float, of) -> dict:
    """The rough cost of section 10's rule (an estimate): a read per unit (or half) that was read (the ledger) and
    holds late code, and per new unit of a tier that is read; a unit that waited is counted in its tier already."""
    reads = [u["id"] for u in units if u["late"] and str(u.get("read", "")).startswith("tier") and
             (u.get("read_before") or u.get("new_unit")) and
             (u.get("half_of") or not any(v.get("half_of") == u["id"] for v in units))]
    whole = [u["id"] for u in units if u["id"] in reads and u["share"] > whole_share]
    by_area: Dict[str, int] = defaultdict(int)
    own_runs = []
    for sweep, rows in places.items():
        if len(rows) >= per_run / 2:
            own_runs.append(sweep)
            continue
        for r in rows:
            by_area[r.get("area") or of(r["file"])] += 1
    area_runs = {a: math.ceil(n / per_run) for a, n in by_area.items() if n}
    total = len(reads) + sum(area_runs.values()) + len(own_runs) + 2 + 1
    return {"estimate": True, "reads": reads, "whole_again": whole, "runs_of_late_places": area_runs,
            "sweeps_with_their_own_run": own_runs, "unused": 2, "verifiers": 1, "runs": total}


def changed_data(args) -> dict:
    git = rc.Git(args.repo)
    commit = git.resolve(args.commit or "HEAD")
    since = git.resolve(args.since)
    unit_map = rc.load_map(args.map or rc.default_map(git))
    private = rc.private_dir(args.private, create=False) if args.private else None
    without = set(commits_of(git, args.without))
    picked = commits_of(git, args.picked)
    up = CatchUp(git, commit, unit_map, since, private)
    fixes, own_rows = set(), {}
    for r in up.ledger:
        if r.get("kind") == "fix task" and r.get("commit"):
            sha_of = git.resolve(r["commit"])
            if str(r.get("id", "")).startswith(OWN_LISTED):
                own_rows[sha_of] = r["id"]  # a removal of unused code or a refactor's step: listed, its own
            else:
                fixes.add(sha_of)  # a fix task: left out ("Leave them out")
    area = lambda p: rc.area_of(unit_map, up.of.get(p))  # noqa: E731
    commits = []
    for sha, subject in first_parent_range(git, since, commit):
        if sha in without or sha in fixes:
            continue
        parent = git.run("rev-parse", f"{sha}^1", check=False).strip()
        paths = changed_files(git, parent, sha)
        in_units = [p for p in paths if up.of.get(p) and not up.of[p].startswith("outside:")]
        changes, _ = up.differ.changes(parent, sha, in_units, paths)
        per_unit: Dict[str, dict] = defaultdict(lambda: {"blocks": 0, "lines": 0})
        for c in changes:
            row = per_unit[up.of[c.path]]
            row["blocks"] += 1
            row["lines"] += len(c.changed_lines)
        if sha in own_rows:
            own = f"own: the ledger's {own_rows[sha]}"
        elif any(p.startswith(OWN_PATHS) or OWN_TOOLS.match(p) for p in paths):
            own = "own: touches the tool or docs/code-review/"
        else:
            own = ""
        index = {(c.path, c.block.name) for c in changes}
        places: Dict[str, int] = {}
        for sweep in rp.SIGNATURES:
            if sweep == "SW1":
                if any(p.startswith(".claude/rules/") for p in paths):
                    n = len(rule_texts_changed(git, parent, sha))
                    if n:
                        places[sweep] = n
                continue
            if not in_units:
                continue
            found, _ = rp.find_places(git, sha, unit_map, sweep, in_units)
            n = sum(1 for p in found if sweep == "FL7" or (p["file"], p.get("function") or "<module>") in index)
            if n:
                places[sweep] = n
        commits.append({"commit": sha, "subject": subject, "own": own, "files": len(paths),
                        "units": dict(sorted(per_unit.items())), "places": places,
                        "changes": [{"file": c.path, **c.block.to_json(), "how": c.how,
                                     "changed_lines": len(c.changed_lines)} for c in changes]})
    data = {"since": since, "commit": commit, "without": sorted(without), "fix_tasks_left_out": sorted(fixes),
            "commits": commits, "estimate": "every cost here is an estimate (section 10's rule)"}
    catalogue = rp.sweeps_catalogue(args.sweeps or rp.default_sweeps(git))
    if picked:
        units = up.unit_changes(picked)
        places, bases, part_bases = {}, {}, {}
        for sweep in catalogue:
            if sweep in rp.MEASURED_SWEEPS:
                continue
            bases[sweep] = up.sweep_base(sweep)
            part_bases.update(up.part_bases(sweep))
            rows = up.late_places(sweep, picked, _chain_file(args, sweep))
            if rows:
                places[sweep] = rows
        # what changed since each sweep's part ran: a verdict on such code no longer holds (the packets leave it
        # out); a verdict not tied to a part goes by the sweep's oldest run
        data["sweep_base"] = bases
        data["part_base"] = part_bases
        data["changed_since"] = {b: sorted(map(list, up.since_base(b, picked)[0]))
                                 for b in set(bases.values()) | set(part_bases.values())}
        data["picked"] = picked
        data["units"] = [u for u in units if u["late"] or u["changed"]]
        data["places"] = places
        data["cost"] = cost(data["units"], places, args.per_run, args.whole_share, area)
        for u in data["units"]:
            # a unit (or half) never read is read whole (section 3.13, "A unit that waited"); one read before is
            # read whole again above the share
            u["first_read"] = not u["read_before"] and str(u.get("read", "")).startswith("tier")
            u["whole"] = u["first_read"] or u["share"] > args.whole_share
        data["notes"] = list(up.notes)
        if not up.ledger:
            data["notes"].append("no ledger (--private): no unit or half counts as read, so the cost counts no read "
                                 "of late code, and every unit of a tier with late code is a first read, read whole")
    else:
        # per commit: a rough cost, each commit alone
        for c in data["commits"]:
            units = sorted(c["units"])
            c["cost"] = {"estimate": True, "reads": len([u for u in units if str((rc.unit_by_id(unit_map, u) or {})
                                                                                  .get("read", "")).startswith("tier")]),
                         "areas": sorted({(rc.unit_by_id(unit_map, u) or {}).get("area") for u in units})}
            c["cost"]["runs"] = c["cost"]["reads"] + len(c["cost"]["areas"]) + (3 if units else 0)
    return data


def _chain_file(args, sweep: str) -> Optional[str]:
    folder = getattr(args, "chain_dir", None)
    if not folder:
        return None
    for ext in (".json", ".md"):
        path = os.path.join(folder, sweep + ext)
        if os.path.exists(path):
            return path
    return None


def changed_markdown(data: dict) -> List[str]:
    out = [f"# Changed after {data['since'][:10]} up to {data['commit'][:10]}", "",
           f"{len(data['commits'])} commits of main's first-parent history (without {len(data['without'])} named and "
           f"{len(data['fix_tasks_left_out'])} fix tasks of the programme). Costs are estimates.", ""]
    out += rc.table(["commit", "subject", "own", "files", "units (blocks/lines)", "places per sweep",
                     "runs (estimate)"],
                    [[c["commit"][:10], c["subject"][:70], c["own"], c["files"],
                      ", ".join(f"{u} {v['blocks']}/{v['lines']}" for u, v in c["units"].items()),
                      ", ".join(f"{s} {n}" for s, n in c["places"].items()),
                      c.get("cost", {}).get("runs", "")] for c in data["commits"]], "lllrlll")
    if "picked" not in data:
        return out
    out += ["", f"## The pick as a whole: {', '.join(p[:10] for p in data['picked'])}", ""]
    out += [f"NOTE {n}" for n in data.get("notes", [])] + ([""] if data.get("notes") else [])
    out += rc.table(["unit", "area", "compared with", "read before", "late blocks", "late lines", "lines", "share",
                     "read whole"],
                    [[u["id"], u["area"], u["base"][:10], "yes" if u["read_before"] else "no", len(u["late"]),
                      u["late_lines"], u["lines"], f"{100 * u['share']:.1f} %", "yes" if u["whole"] else ""]
                     for u in data["units"] if u["late"]], "lllrrrrrl")
    for u in data["units"]:
        if u["late"]:
            out += ["", f"### {u['id']}: late functions and blocks", ""]
            out += rc.table(["file", "name", "kind", "lines", "how", "late lines"],
                            [[x["file"], x["name"], x["kind"], f"{x['start']}-{x['end']}", x["how"], x["late_lines"]]
                             for x in u["late"]], "lllllr")
    out += ["", "## Late places per sweep", ""]
    out += rc.table(["sweep", "late places", "files"],
                    [[s, len(rows), ", ".join(sorted({r["file"] for r in rows}))[:150]]
                     for s, rows in data["places"].items()], "lrl") if data["places"] else ["(none)"]
    c = data["cost"]
    out += ["", "## The cost (estimate, section 10's rule)", "",
            f"- reads of late code: {len(c['reads'])} ({', '.join(c['reads']) or 'none'}); read whole again: "
            f"{', '.join(c['whole_again']) or 'none'}",
            f"- runs of late places by area: " + (", ".join(f"{a} {n}" for a, n in c["runs_of_late_places"].items())
                                                 or "none"),
            f"- sweeps with a run of their own: {', '.join(c['sweeps_with_their_own_run']) or 'none'}",
            f"- unused code: {c['unused']}; verifiers: {c['verifiers']}", f"- in all: about {c['runs']} runs"]
    return out


def cmd_changed(args) -> int:
    out_dir = rc.private_dir(args.out) if args.out else None
    data = changed_data(args)
    text = "\n".join(changed_markdown(data))
    print(text)
    if out_dir:
        print("written", rc.write_json(out_dir, "changed.json", data))
        print("written", rc.write_text(out_dir, "changed.md", text))
    return 0


# ---------------------------------------------------------------- places --since, and the late packets

def late_places(git: rc.Git, commit: str, unit_map: dict, sweep: str, catalogue: Dict[str, dict], args) -> dict:
    """`places SWEEP --since C --picked A,B`: the sweep's late places, compared with the commit of the sweep's run
    in the ledger (else C)."""
    if sweep not in catalogue:
        raise rc.Refused(f"no such sweep in sweeps.md: {sweep}")
    picked = commits_of(git, args.picked)
    if not picked:
        raise rc.Refused("refused: --since needs --picked (the commits the user picked)")
    private = rc.private_dir(args.private, create=False) if getattr(args, "private", None) else None
    up = CatchUp(git, commit, unit_map, git.resolve(args.since), private)
    since = up.sweep_base(sweep)
    places = up.late_places(sweep, picked, getattr(args, "chain", None))
    for p in places:
        p["sweeps"] = [sweep]
    parts = rp.group(places, args.parts) if getattr(args, "parts", None) else ([places] if places else [])
    return {"sweep": sweep, "title": catalogue[sweep]["title"], "commit": commit, "search": "late places",
            "late": f"changed since the run of the part that holds each place (else {since[:10]}) and changed by "
                    f"{', '.join(p[:10] for p in picked)}" + "".join(f"; NOTE {n}" for n in up.notes),
            "runs_in_sweeps_md": catalogue[sweep]["runs"], "places": len(places),
            "parts": [{"id": f"late-{sweep}" + (f"-p{i}" if len(parts) > 1 else ""), "places": rows}
                      for i, rows in enumerate(parts, 1)]}


def _late_json(private: str) -> dict:
    data = rp._read_json(os.path.join(private, "late", "changed.json"))
    if not data or "picked" not in data:
        raise rc.Refused(f"refused: a catch-up packet needs {private}/late/changed.json (changed --since C --picked "
                         f"A,B --out {private}/late)")
    return data


def late_unit_packet(git, commit, unit_map, unit, half, files, private, write, args) -> List[str]:
    data = _late_json(private)
    uid = half["id"] if half else unit["id"]
    row = next((u for u in data["units"] if u["id"] == uid), None)
    late = row["late"] if row else []
    lines = ["# The late code", "", f"Picked: {', '.join(p[:10] for p in data['picked'])}; compared with "
             f"{(row or {}).get('base', data['since'])[:10]}.", ""]
    if row and row.get("first_read"):
        lines += ["Not read before (the ledger holds no read of it): read the whole of it, as a unit read "
                  "(section 3.13, \"A unit that waited\").", ""]
    elif row and row.get("whole"):
        lines += [f"More than about a third of the unit's lines are late ({100 * row['share']:.1f} %): read the "
                  "whole unit, as a unit read.", ""]
    lines += rc.table(["file", "name", "kind", "lines", "how", "late lines"],
                      [[x["file"], x["name"], x["kind"], f"{x['start']}-{x['end']}", x["how"], x["late_lines"]]
                       for x in late], "lllllr") if late else ["(no late code in this unit)"]
    card = os.path.join(private, "cards", f"{unit['id']}.md")
    lines += ["", "## The unit's earlier card", ""]
    if os.path.exists(card):
        with open(card, encoding="utf-8") as f:
            lines.append(f.read())
    else:
        lines.append(f"(no card: {card} does not exist)")
    lines += ["", "## Its earlier findings", ""]
    found = []
    folder = os.path.join(private, "findings")
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            # the unit's own files: `<id>.json`, a half's `<id>a.json`, `<id>-...json`; never D10's for D1
            if re.fullmatch(rf"{re.escape(unit['id'])}[ab]?(?:[-_.][^/\\]*)?\.json", name):
                for f in rp._read_json(os.path.join(folder, name)) or []:
                    if isinstance(f, dict):
                        found.append(f"- {f.get('id')} {f.get('grade')} {f.get('file')} {f.get('symbol')}: "
                                     f"{f.get('what')}")
    lines += found or [f"(none in {folder})"]
    lines += ["", "## The places that call the late code", ""]
    names = {x["name"].rsplit(".", 1)[-1] for x in late if x["kind"] == "function"}
    calls = []
    for path in [p for p in git.files(commit) if p.endswith(".py") and not p.startswith("docs/")]:
        text = git.text(commit, path) or ""
        hits = [(n, i) for i, ln in enumerate(text.splitlines(), 1) for n in names if re.search(rf"\b{n}\(", ln)
                and not re.match(rf"\s*(async\s+)?def {n}\b", ln)]
        if hits:
            fns, _ = rc.python_outline(text)
            for n, i in hits:
                fn = rc.innermost(fns, i)
                calls.append([path, fn.name if fn else "(module)", i, n])
    lines += rc.table(["file", "function", "line", "calls"], calls[:200], "llrl") if calls else ["(none found)"]
    write("late.md", "\n".join(lines))
    start = rp._read_json(os.path.join(private, "unused", "unused.json")) or {}
    again = rp._read_json(os.path.join(private, "late", "unused.json")) or {}
    known = {(c.get("scan"), c.get("file"), c.get("symbol")) for c in
             (c for rows in start.get("by_unit", {}).values() for c in rows)}
    ranges = [(x["file"], x["start"], x["end"]) for x in late]
    new = [c for c in again.get("by_unit", {}).get(unit["id"], [])
           if (c.get("scan"), c.get("file"), c.get("symbol")) not in known and
           (c.get("line") is None or any(c["file"] == f and s <= c["line"] <= e for f, s, e in ranges))]
    note = None if again else f"no catch-up candidates: {private}/late/unused.json does not exist (unused --out)"
    path = rc.write_json(os.path.join(private, "packets", f"late-{uid}"), "candidates.json",
                         {"note": note, "candidates": new})
    return ["", f"A read of late code (spec.md, section 3.13): the late functions and blocks are in late.md "
                f"({len(late)}); {path} holds the new unused-code candidates in that code."]


def late_area_packet(git, commit, unit_map, pid, private, write, args) -> Tuple[List[str], List[str], List[dict]]:
    data = _late_json(private)
    m = re.fullmatch(r"late-(.+?)(?:-p(\d+))?", pid)
    area, k = m.group(1), int(m.group(2) or 1)
    of, _ = rc.owners(unit_map, git.files(commit))
    rows: Dict[Tuple[str, str], dict] = {}
    own_runs = set(data["cost"]["sweeps_with_their_own_run"])
    for sweep, places in data["places"].items():
        if sweep in own_runs:
            continue
        for p in places:
            if (p.get("area") or rc.area_of(unit_map, of.get(p["file"]))) != area:
                continue
            key = (p["file"], p.get("function") or f"line {p.get('line')}")
            row = rows.setdefault(key, {"file": p["file"], "function": p.get("function"), "line": p.get("line"),
                                        "what": p.get("what", ""), "sweeps": []})
            if sweep not in row["sweeps"]:
                row["sweeps"].append(sweep)
            if p.get("kind") == "tool_server":  # the whole file's leads, as for a sweep's part (place_spans)
                row["kind"] = "tool_server"
    places = sorted(rows.values(), key=lambda r: (r["file"], r.get("line") or 0))
    per_run = getattr(args, "per_run", None) or LATE_PER_RUN
    parts = rp.group(places, max(1, math.ceil(len(places) / per_run))) if places else []
    if k > max(len(parts), 1):
        raise rc.Refused(f"the area {area} has {len(parts)} runs of late places, not {k}")
    mine = parts[k - 1] if parts else []
    write("places.md", "\n".join(rp.places_markdown({"sweep": pid, "title": f"late places of the area {area}",
                                                     "commit": commit, "search": "late places", "late": "yes",
                                                     "places": len(mine), "runs_in_sweeps_md": "-",
                                                     "parts": [{"id": pid, "places": mine}]})))
    job = [f"# {pid}: a run of late places of the area {area}", "", f"Commit: {commit}. Picked: "
           f"{', '.join(p[:10] for p in data['picked'])}.", f"Places: {len(mine)} (part {k} of {len(parts)}); each "
           "row names the sweeps that ask of it (places.md).", "", "Files:"]
    files = sorted({p["file"] for p in mine})
    return files, job + [f"- {p}" for p in files], mine


def late_sweep_packet(git, commit, unit_map, pid, private, write, args) -> Tuple[List[str], List[str], List[dict]]:
    data = _late_json(private)
    sweep = pid[len("late-"):]
    mine = [dict(p, sweeps=[sweep]) for p in data["places"].get(sweep, [])]
    write("places.md", "\n".join(rp.places_markdown({"sweep": pid, "title": f"the late places of {sweep}",
                                                     "commit": commit, "search": "late places", "late": "yes",
                                                     "places": len(mine), "runs_in_sweeps_md": "-",
                                                     "parts": [{"id": pid, "places": mine}]})))
    files = sorted({p["file"] for p in mine})
    job = [f"# {pid}: the sweep {sweep} over its late places", "", f"Commit: {commit}. Places: {len(mine)}.", "",
           "Files:"] + [f"- {p}" for p in files]
    return files, job, mine


def add_parsers(add) -> None:
    c = add("changed", "the catch-up: commits after C with their changed code; with --picked the late code")
    c.add_argument("--since", required=True, help="the start commit")
    c.add_argument("--without", help="commits to leave out, comma-separated")
    c.add_argument("--picked", help="the commits the user picked, comma-separated")
    c.add_argument("--private", help="the private folder: its ledger.json gives the commits of reads, runs and "
                                     "fix tasks")
    c.add_argument("--sweeps", help="the catalogue (default: docs/code-review/sweeps.md of the working tree)")
    c.add_argument("--chain-dir", help="a folder with the chains of SW3, FL1, FL5, FL6, FL9, FL11 (<sweep>.json)")
    c.add_argument("--per-run", type=int, default=LATE_PER_RUN, help=f"late places one run judges (default "
                                                                     f"{LATE_PER_RUN}, as the pilot measured); a sweep "
                                                                     "with at least half as many keeps a run of its own")
    c.add_argument("--whole-share", type=float, default=0.33, help="above this share of late lines a unit is read "
                                                                   "whole again (default 0.33)")
    c.add_argument("--out", help="write changed.json and changed.md into this folder (outside the tracked tree)")
    c.set_defaults(run=cmd_changed)
