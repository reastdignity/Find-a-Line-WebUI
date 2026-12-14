"""The shared pieces of the code review's helper tool (tools/review_units.py; docs/code-review/spec.md, section 5.3):
reading a commit through git, the unit map and its patterns, the outline of a file, the guard on where the tool
writes, and small output helpers. Not run by itself.

- **Git.** Every file is read from a named commit (`git ls-tree -r -z`, one `git cat-file --batch` process), never
  from the folder tree: other checkouts live under `.claude/worktrees/`. The environment is passed to git as it is
  and never read or printed.
- **The map's patterns** (`map_regex`): `**` any path, `*` within one folder; an exact path beats a pattern, then
  the pattern with more fixed characters wins (`weight`). A rule's `paths:` globs follow tests/test_instructions.py
  instead (`rule_regex`: `**/` is an optional run of folders).
- **The outline** of a file (`Fn`): Python by `ast` (functions, methods and nested functions, each with its range
  from its first decorator to its last line and its own lines without the functions nested in it; classes as
  containers); the viewer's TypeScript and JavaScript by the compiler in the repository's `viewer/node_modules`
  (TypeScript 7's API, a small Node script run once for all files; named functions only: declarations, methods,
  accessors, constructors, and arrow functions or function expressions bound to a variable or a property; an
  anonymous callback belongs to the function around it). Without Node or the compiler the files come without
  functions and one line says so.
- **The count** a unit reader gives per file (`counted_entries`): the outline's entries, a class one entry; for a
  half those whose first line lies in it. `packet` prints it and `validate` checks against it.
- **The write guard** (`private_dir`): the tool writes a packet, a ledger or any output file only outside a
  repository or into a folder its repository ignores (`local/`): the repository is public.
- **Tokens** are estimated as bytes / 3.5 (code and English prose in Claude's tokenizer run at about 3 to 4
  bytes a token; an estimate, never a count).
"""

import ast
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tokenize
from dataclasses import asdict, dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

BYTES_PER_TOKEN = 3.5
LATE_PER_RUN = 150  # the catch-up's late places one run judges: a sweep's run judged about 150 in the pilot (item 39)
DATA_SUFFIXES = (".npz", ".pem", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2", ".tif",
                 ".tiff", ".gz", ".zip", ".arrow", ".lerc", ".pdf", ".mp3", ".mp4", ".webm", ".sqlite")
TS_SUFFIXES = (".ts", ".tsx", ".js", ".mjs")
KERNEL_DECORATORS = ("njit", "jit", "vectorize", "guvectorize", "cfunc", "stencil", "generated_jit")
CODE_SUFFIXES = (".py", ".ts", ".tsx", ".js", ".mjs", ".sh", ".css", ".html", ".yaml", ".yml", ".toml", ".json",
                 ".conf", ".bat", ".command", ".ps1", ".sql", ".cfg", ".ini")
# what a name ending in one of these is: a file, not a function (`store.py: ...` in an account, `notes.md` in a digest)
FILE_SUFFIXES = CODE_SUFFIXES + DATA_SUFFIXES + (".md", ".txt", ".csv", ".log", ".env", ".xml", ".lock", ".cff")


def is_file_name(name: str) -> bool:
    """A word that names a file or a folder (a slash, or a file suffix), not a function."""
    return "/" in name or "\\" in name or name.lower().endswith(FILE_SUFFIXES)


class Refused(Exception):
    """A request the tool refuses (a write into a tracked tree, an unknown state): one line for the user."""


# ---------------------------------------------------------------- git

class Git:
    """A repository read through git. `files`, `text` and `blob` read a commit; nothing reads the folder tree."""

    def __init__(self, repo: str):
        self.repo = os.path.abspath(repo or os.getcwd())
        self.top = self.run("rev-parse", "--show-toplevel").strip()
        self._batch = None
        self._check = None
        self._cache: Dict[Tuple[str, str], Optional[bytes]] = {}

    def run(self, *args: str, check: bool = True, input: Optional[str] = None) -> str:
        result = subprocess.run(["git", "-C", self.repo, *args], capture_output=True, input=input,
                                encoding="utf-8", errors="replace")
        if check and result.returncode != 0:
            raise Refused(f"git {' '.join(args[:3])} failed: {result.stderr.strip().splitlines()[-1:]}")
        return result.stdout

    def resolve(self, rev: str) -> str:
        """The full hash of a commit, or Refused."""
        out = self.run("rev-parse", "--verify", "--quiet", rev + "^{commit}", check=False).strip()
        if not out:
            raise Refused(f"no such commit: {rev}")
        return out

    def short(self, sha: str) -> str:
        return self.run("rev-parse", "--short", sha).strip()

    def files(self, commit: str) -> List[str]:
        """The tracked files of a commit, sorted as git sorts them."""
        out = self.run("ls-tree", "-r", "-z", "--name-only", commit)
        return [p for p in out.split("\0") if p]

    def sizes(self, commit: str) -> Dict[str, int]:
        """{path: bytes} of the blobs of a commit."""
        out = self.run("ls-tree", "-r", "-z", "-l", commit)
        sizes = {}
        for entry in out.split("\0"):
            if not entry:
                continue
            meta, path = entry.split("\t", 1)
            parts = meta.split()
            if parts[1] == "blob":
                sizes[path] = int(parts[3])
        return sizes

    def blob(self, commit: str, path: str) -> Optional[bytes]:
        """The bytes of a file at a commit, None where it does not exist."""
        key = (commit, path)
        if key in self._cache:
            return self._cache[key]
        if self._batch is None:
            self._batch = subprocess.Popen(["git", "-C", self.repo, "cat-file", "--batch"], stdin=subprocess.PIPE,
                                           stdout=subprocess.PIPE)
        self._batch.stdin.write(f"{commit}:{path}\n".encode("utf-8"))
        self._batch.stdin.flush()
        header = self._batch.stdout.readline().decode("utf-8", "replace").split()
        if len(header) < 3 or header[1] != "blob":
            data = None
        else:
            size = int(header[2])
            data = self._read(size)
            self._read(1)  # the newline after the object
        if len(self._cache) < 20000:
            self._cache[key] = data
        return data

    def _read(self, size: int) -> bytes:
        chunks, left = [], size
        while left > 0:
            chunk = self._batch.stdout.read(left)
            if not chunk:
                break
            chunks.append(chunk)
            left -= len(chunk)
        return b"".join(chunks)

    def info(self, commit: str, path: str) -> Optional[Tuple[str, str, int]]:
        """(type, object id, size) of a path at a commit, None where it does not exist."""
        if self._check is None:
            self._check = subprocess.Popen(["git", "-C", self.repo, "cat-file", "--batch-check"],
                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self._check.stdin.write(f"{commit}:{path}\n".encode("utf-8"))
        self._check.stdin.flush()
        header = self._check.stdout.readline().decode("utf-8", "replace").split()
        if len(header) < 3 or header[1] == "missing":
            return None
        return header[1], header[0], int(header[2])

    def text(self, commit: str, path: str) -> Optional[str]:
        data = self.blob(commit, path)
        return None if data is None else data.decode("utf-8", "replace")

    def close(self) -> None:
        for name in ("_batch", "_check"):
            process = getattr(self, name, None)
            if process is not None:
                process.stdin.close()
                process.wait(timeout=30)
                process.stdout.close()
                setattr(self, name, None)

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 - at interpreter exit the pipes may be gone
            pass


# ---------------------------------------------------------------- the map

def map_regex(pattern: str) -> "re.Pattern":
    """A pattern of the unit map as a regular expression: `**` any path, `*` within one folder."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + r"\Z")


def weight(pattern: str) -> Tuple[int, int]:
    """How specific a pattern is: an exact path beats a pattern, then the pattern with more fixed characters."""
    return (0 if "*" in pattern else 1, len(pattern.replace("*", "")))


def rule_regex(glob: str) -> "re.Pattern":
    """A glob of a rule's `paths:` as tests/test_instructions.py reads it (`**/` an optional run of folders)."""
    out, i = "", 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif glob.startswith("**", i):
            out, i = out + ".*", i + 2
        elif glob[i] == "*":
            out, i = out + "[^/]*", i + 1
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return re.compile(out + r"\Z")


def load_map(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        raise Refused(f"cannot read the map {path}: {e.strerror}")
    except ValueError as e:
        raise Refused(f"the map {path} is not JSON: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("units"), list):
        raise Refused(f"the map {path} has no list of units")
    return data


def default_map(git: Git) -> str:
    return os.path.join(git.top, "docs", "code-review", "units.json")


def owners(unit_map: dict, paths: Sequence[str]) -> Tuple[Dict[str, str], List[str]]:
    """{path: owner} (a unit's id, or `outside:<group>`) and the problems: no owner, two owners, a pattern that owns
    nothing."""
    rows = []  # (owner, pattern, regex)
    for unit in unit_map["units"]:
        rows += [(unit["id"], p, map_regex(p)) for p in unit.get("patterns", [])]
    for group, value in (unit_map.get("outside") or {}).items():
        rows += [("outside:" + group, p, map_regex(p)) for p in value.get("patterns", [])]
    of, problems = {}, []
    owned = set()
    for path in paths:
        hits = [(weight(p), owner, p) for owner, p, rx in rows if rx.match(path)]
        if not hits:
            problems.append(f"no owner: {path}")
            continue
        best = max(w for w, _, _ in hits)
        winners = sorted({owner for w, owner, _ in hits if w == best})
        if len(winners) > 1:
            problems.append(f"two owners {winners}: {path}")
        of[path] = winners[0]
        # a pattern owns the file when the file went to the pattern's owner (as the model script counts)
        owned.update((owner, p) for w, owner, p in hits if owner == winners[0])
    for owner, pattern, _ in rows:
        if (owner, pattern) not in owned:
            problems.append(f"pattern owns no file: {owner} {pattern}")
    return of, problems


def unit_by_id(unit_map: dict, uid: str) -> Optional[dict]:
    for unit in unit_map["units"]:
        if unit["id"] == uid:
            return unit
    return None


def data_paths(unit_map: dict) -> set:
    """The files the map marks as data (lines null)."""
    out = set()
    for unit in unit_map["units"]:
        for entry in unit.get("files", []):
            if isinstance(entry, list) and len(entry) == 2 and entry[1] is None:
                out.add(entry[0])
    return out


def is_data(path: str, data: Optional[bytes], marked: set) -> bool:
    if path in marked or path.lower().endswith(DATA_SUFFIXES):
        return True
    return data is not None and b"\0" in data[:8192]


def line_count(data: Optional[bytes]) -> int:
    return 0 if data is None else data.count(b"\n")


def area_of(unit_map: dict, owner: Optional[str]) -> str:
    if owner is None:
        return "none"
    if owner.startswith("outside:"):
        return owner
    unit = unit_by_id(unit_map, owner)
    return unit.get("area", "?") if unit else "?"


# ---------------------------------------------------------------- the outline

@dataclass
class Fn:
    """A function, method or class of a file: its qualified name, kind, first and last line (1-based, inclusive),
    its own lines (without what is nested in it), the first line of its signature and of its docstring."""
    name: str
    kind: str  # function, method, class
    start: int
    end: int
    own: int = 0
    signature: str = ""
    doc: str = ""
    kernel: bool = False
    parent: Optional[str] = None
    route: Optional[str] = None  # the first string of a decorator call (a route's path)
    children: List[Tuple[int, int]] = field(default_factory=list, repr=False)

    @property
    def lines(self) -> int:
        return self.end - self.start + 1

    @property
    def is_function(self) -> bool:
        return self.kind != "class"

    def to_json(self) -> dict:
        out = asdict(self)
        out.pop("children")
        return out


def _decorator_name(node: ast.expr) -> str:
    target = node.func if isinstance(node, ast.Call) else node
    try:
        return ast.unparse(target)
    except Exception:  # noqa: BLE001 - a decorator the unparser cannot write
        return ""


def python_outline(source: str) -> Tuple[List[Fn], Optional[str]]:
    """The functions and classes of a Python file, in the order of their first lines, and a note when the file does
    not parse."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError) as e:
        return [], f"does not parse: {e.__class__.__name__} at line {getattr(e, 'lineno', '?')}"
    lines = source.splitlines()
    out: List[Fn] = []

    def visit(node, prefix: str, parent: Optional[Fn], in_class: bool):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                start = min([child.lineno] + [d.lineno for d in child.decorator_list])
                name = prefix + child.name
                kind = "class" if isinstance(child, ast.ClassDef) else ("method" if in_class else "function")
                head = lines[child.lineno - 1].strip() if child.lineno - 1 < len(lines) else ""
                doc = ast.get_docstring(child, clean=True) or ""
                route = None
                for d in child.decorator_list:
                    if isinstance(d, ast.Call) and d.args and isinstance(d.args[0], ast.Constant) and \
                            isinstance(d.args[0].value, str):
                        route = d.args[0].value
                        break
                kernel = any(_decorator_name(d).rsplit(".", 1)[-1] in KERNEL_DECORATORS for d in child.decorator_list)
                fn = Fn(name=name, kind=kind, start=start, end=child.end_lineno, signature=head[:200],
                        doc=doc.strip().splitlines()[0][:200] if doc.strip() else "", kernel=kernel,
                        parent=parent.name if parent else None, route=route)
                out.append(fn)
                if parent is not None:
                    parent.children.append((fn.start, fn.end))
                visit(child, name + ".", fn, isinstance(child, ast.ClassDef))
            else:
                visit(child, prefix, parent, in_class)

    visit(tree, "", None, False)
    for fn in out:
        fn.own = fn.lines - sum(e - s + 1 for s, e in fn.children)
    out.sort(key=lambda f: (f.start, -f.end))
    return out, None


NODE_SCRIPT = r"""
import { pathToFileURL } from "node:url";
import path from "node:path";
import fs from "node:fs";
const [modules, input] = process.argv.slice(2);
const load = (p) => import(pathToFileURL(path.join(modules, "typescript", p)).href);
const api = await load("dist/api/sync/api.js");
const { SyntaxKind } = await load("dist/ast/index.js");
const { createVirtualFileSystem } = await load("dist/api/fs.js");
const files = JSON.parse(fs.readFileSync(input, "utf8"));
const names = Object.keys(files);
const virtual = { "/v/tsconfig.json": JSON.stringify({ files: names, compilerOptions: {
  noLib: true, noResolve: true, allowJs: true, jsx: "preserve", types: [] } }) };
for (const n of names) virtual["/v/" + n] = files[n];
const client = new api.API({ fs: createVirtualFileSystem(virtual), cwd: "/v" });
const out = {};
try {
  const project = client.updateSnapshot({ openProject: "/v/tsconfig.json" }).getProject("/v/tsconfig.json");
  for (const n of names) {
    const sf = project.program.getSourceFile("/v/" + n);
    const found = [];
    const line = (pos) => sf.getLineAndCharacterOfPosition(pos).line + 1;
    const nameOf = (node) => {
      const k = SyntaxKind[node.kind];
      if (k === "ArrowFunction" || k === "FunctionExpression") {
        const p = node.parent, pk = p ? SyntaxKind[p.kind] : "";
        if ((pk === "VariableDeclaration" || pk === "PropertyAssignment" || pk === "PropertyDeclaration") &&
            p.name && p.name.text) return [p.name.text, "function"];
        if (k === "FunctionExpression" && node.name && node.name.text) return [node.name.text, "function"];
        return null;
      }
      if (k === "FunctionDeclaration") return node.name ? [node.name.text, "function"] : ["default", "function"];
      if (k === "MethodDeclaration" || k === "GetAccessor" || k === "SetAccessor")
        return node.name && node.name.text ? [node.name.text, "method"] : null;
      if (k === "Constructor") return ["constructor", "method"];
      if (k === "ClassDeclaration" || k === "ClassExpression") return node.name ? [node.name.text, "class"] : null;
      return null;
    };
    const walk = (node, prefix, parent) => {
      node.forEachChild((child) => {
        const named = nameOf(child);
        if (named) {
          let start = child.getStart(sf);
          const p = child.parent, pk = p ? SyntaxKind[p.kind] : "";
          if (pk === "VariableDeclaration" || pk === "PropertyAssignment" || pk === "PropertyDeclaration") {
            let s = p;
            if (pk === "VariableDeclaration" && p.parent && p.parent.parent) s = p.parent.parent;
            start = s.getStart(sf);
          }
          const name = prefix + named[0];
          found.push([name, named[1], line(start), line(child.end), parent]);
          walk(child, name + ".", name);
        } else {
          walk(child, prefix, parent);
        }
      });
    };
    walk(sf, "", null);
    out[n] = found;
  }
} finally {
  client.close();
}
process.stdout.write(JSON.stringify(out));
"""


def ts_outlines(repo_dir: str, files: Dict[str, str]) -> Tuple[Dict[str, List[Fn]], Optional[str]]:
    """The outlines of the viewer's TypeScript and JavaScript files, by the compiler in `<repo>/viewer/node_modules`.
    Without Node or the compiler: no functions, and a note of one line."""
    if not files:
        return {}, None
    modules = os.path.join(repo_dir, "viewer", "node_modules")
    node = shutil.which("node")
    if node is None:
        return {p: [] for p in files}, "Node was not found: the viewer's files are given without functions"
    if not os.path.isfile(os.path.join(modules, "typescript", "dist", "api", "sync", "api.js")):
        return {p: [] for p in files}, ("the TypeScript compiler's API is not in viewer/node_modules (npm ci there): "
                                        "the viewer's files are given without functions")
    folder = tempfile.mkdtemp(prefix="review-units-")
    try:
        script = os.path.join(folder, "outline.mjs")
        data = os.path.join(folder, "files.json")
        with open(script, "w", encoding="utf-8") as f:
            f.write(NODE_SCRIPT)
        with open(data, "w", encoding="utf-8") as f:
            json.dump(files, f)
        result = subprocess.run([node, script, modules, data], capture_output=True, encoding="utf-8",
                                errors="replace", timeout=600)
        if result.returncode != 0:
            last = (result.stderr.strip().splitlines() or ["no message"])[-1][:200]
            return {p: [] for p in files}, f"the compiler's outline failed ({last}): the viewer's files are given " \
                                           "without functions"
        raw = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        return {p: [] for p in files}, f"the compiler's outline failed ({e.__class__.__name__}): the viewer's " \
                                       "files are given without functions"
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    out = {}
    for path, rows in raw.items():
        lines = files[path].splitlines()
        fns = []
        for name, kind, start, end, parent in rows:
            head = lines[start - 1].strip() if 0 < start <= len(lines) else ""
            fns.append(Fn(name=name, kind=kind, start=start, end=end, signature=head[:200],
                          doc=_ts_doc(lines, start), parent=parent))
        by_name = {f.name: f for f in fns}
        for f in fns:
            if f.parent in by_name:
                by_name[f.parent].children.append((f.start, f.end))
        for f in fns:
            f.own = f.lines - sum(e - s + 1 for s, e in f.children)
        fns.sort(key=lambda f: (f.start, -f.end))
        out[path] = fns
    return out, None


def _ts_doc(lines: List[str], start: int) -> str:
    """The first line of a JSDoc or line comment right above a TypeScript function."""
    i = start - 2
    if i < 0 or i >= len(lines):
        return ""
    above = lines[i].strip()
    if above.endswith("*/"):
        j = i
        while j >= 0 and "/**" not in lines[j] and "/*" not in lines[j]:
            j -= 1
        block = [re.sub(r"^\s*(/\*\*?|\*/?)\s?", "", ln).strip() for ln in lines[max(j, 0):i + 1]]
        block = [b for b in block if b and b != "/"]
        return block[0][:200] if block else ""
    if above.startswith("//"):
        j = i
        while j > 0 and lines[j - 1].strip().startswith("//"):
            j -= 1
        return lines[j].strip().lstrip("/").strip()[:200]
    return ""


def is_viewer_code(path: str) -> bool:
    return path.startswith("viewer/") and not path.startswith(("viewer/dist/", "viewer/node_modules/")) and \
        path.endswith(TS_SUFFIXES)


def outlines(git: Git, commit: str, paths: Iterable[str], node_repo: Optional[str] = None
             ) -> Tuple[Dict[str, List[Fn]], List[str]]:
    """{path: [Fn]} of the Python files and the viewer's code among the paths at a commit; other files get no
    entry. The notes say what could not be outlined. `node_repo`: where viewer/node_modules is (default: the
    repository's top)."""
    out: Dict[str, List[Fn]] = {}
    notes: List[str] = []
    ts: Dict[str, str] = {}
    for path in paths:
        if path.endswith(".py"):
            text = git.text(commit, path)
            if text is None:
                continue
            fns, note = python_outline(text)
            out[path] = fns
            if note:
                notes.append(f"{path}: {note}")
        elif is_viewer_code(path):
            text = git.text(commit, path)
            if text is not None:
                ts[path] = text
    if ts:
        found, note = ts_outlines(node_repo or git.top, ts)
        out.update(found)
        if note:
            notes.append(note)
    return out, notes


def in_half(fn: Fn, half: Optional[dict]) -> bool:
    """Whether an entry of the outline is a half's (`{start, end}`; None: the whole file): its first line lies in the
    half. A function that begins in the other half is that half's entry, though its opening part may travel with
    this one (a file cut between two groups of one function's nested functions)."""
    return not half or half["start"] <= fn.start <= half["end"]


def counted_entries(fns: Sequence[Fn], half: Optional[dict] = None) -> List[Fn]:
    """The entries a reader counts as `<all>` in its account's `<file>: <read> of <all>`
    (docs/code-review/instructions/common.md): every function, method, nested function and class of the file's
    outline, a class one entry; for a half those `in_half`, the entries outline.md shows without "(other half)".
    `packet` prints this number and `validate` checks the account against it, so the two cannot drift."""
    return [fn for fn in fns if in_half(fn, half)]


def outline_unmade(path: str, notes: Sequence[str]) -> bool:
    """Whether the notes of `outlines` say a file's outline could not be made (no Node or compiler for the viewer's
    code, a file that does not parse): its entries are then unknown, not none."""
    return (is_viewer_code(path) and any("without functions" in n for n in notes)) or \
        any(n.startswith(path + ":") for n in notes)


def innermost(fns: Sequence[Fn], line: int, functions_only: bool = True) -> Optional[Fn]:
    """The innermost function (or class) holding a line."""
    best = None
    for fn in fns:
        if functions_only and not fn.is_function:
            continue
        if fn.start <= line <= fn.end and (best is None or fn.lines <= best.lines):
            best = fn
    return best


# ---------------------------------------------------------------- code lines

def python_code_lines(source: str) -> Tuple[set, Optional[str]]:
    """The line numbers of a Python file that hold code: not blank, not only a comment, not part of a docstring."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError) as e:
        return set(), f"does not parse: {e.__class__.__name__}"
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and \
                    isinstance(first.value.value, str):
                docs.update(range(first.lineno, first.end_lineno + 1))
    code = set()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type in (tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT,
                            tokenize.ENDMARKER, tokenize.ENCODING):
                continue
            code.update(range(tok.start[0], tok.end[0] + 1))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return set(), "does not tokenize"
    return code - docs, None


def c_like_code_lines(source: str) -> set:
    """The line numbers of a TypeScript, JavaScript or CSS file that hold code: not blank, not only a comment.
    A small scanner: strings and template literals are skipped whole, so a `//` inside one is not a comment."""
    code = set()
    i, n, line = 0, len(source), 1
    state = "code"
    quote = ""
    while i < n:
        c = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if c == "\n":
            line += 1
            if state == "line":
                state = "code"
            i += 1
            continue
        if state == "code":
            if c == "/" and nxt == "/":
                state = "line"
                i += 2
                continue
            if c == "/" and nxt == "*":
                state = "block"
                i += 2
                continue
            if c in "'\"`":
                state, quote = "string", c
            if not c.isspace():
                code.add(line)
            i += 1
        elif state == "string":
            code.add(line)
            if c == "\\":
                i += 2
                continue
            if c == quote:
                state = "code"
            i += 1
        elif state == "block":
            if c == "*" and nxt == "/":
                state = "code"
                i += 2
                continue
            i += 1
        else:  # line comment
            i += 1
    return code


def code_lines(path: str, text: str) -> Tuple[set, Optional[str]]:
    if path.endswith(".py"):
        return python_code_lines(text)
    if path.endswith(TS_SUFFIXES + (".css",)):
        return c_like_code_lines(text), None
    out = set()
    for number, raw in enumerate(text.splitlines(), 1):
        s = raw.strip()
        if s and not s.startswith(("#", "//", ";")):
            out.add(number)
    return out, None


# ---------------------------------------------------------------- modules and imports

def module_name(path: str) -> Optional[str]:
    """The module a Python file is imported as: `sources/net.py` -> sources.net, `x/__init__.py` -> x; a tool
    (`tools/x.py`) and a test helper by its stem, since tests put tools/ and tests/ on the path."""
    if not path.endswith(".py"):
        return None
    parts = path[:-3].split("/")
    if parts[0] in ("tools", "tests") and len(parts) == 2:
        return parts[1]
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) if parts else None


def imports_of(source: str, path: str) -> set:
    """The modules a Python file imports (absolute dotted names, relative imports resolved; for `from a import b`
    both `a` and `a.b`)."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return set()
    package = path[:-3].split("/")[:-1] if path.endswith(".py") else []
    if path.endswith("__init__.py"):
        package = path.split("/")[:-1]
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[:len(package) - node.level + 1] if node.level > 1 else package
                stem = ".".join(base + ([node.module] if node.module else []))
            else:
                stem = node.module or ""
            if stem:
                out.add(stem)
            for alias in node.names:
                out.add(f"{stem}.{alias.name}" if stem else alias.name)
    return out


# ---------------------------------------------------------------- the rules

@dataclass
class Rule:
    """A rule file of `.claude/rules/`: its name, text (CRLF made LF), `paths:` globs, and its bullets under
    "Must stay in sync" as (first line, text)."""
    name: str
    text: str
    globs: List[str]
    bullets: List[Tuple[int, str]]

    def matches(self, path: str) -> bool:
        return any(rule_regex(g).match(path) for g in self.globs)

    @property
    def bytes(self) -> int:
        return len(self.text.encode("utf-8"))


def parse_rule(name: str, text: str) -> Rule:
    text = text.replace("\r\n", "\n")
    lines = text.split("\n")
    globs = []
    if lines and lines[0] == "---" and "---" in lines[1:]:
        end = lines.index("---", 1)
        globs = [m.group(1) for m in (re.fullmatch(r'\s+-\s+"([^"]+)"', ln) for ln in lines[1:end]) if m]
    bullets: List[Tuple[int, str]] = []
    inside = False
    for number, line in enumerate(lines, 1):
        if line.startswith("## "):
            inside = line.strip().lower().startswith("## must stay in sync")
            continue
        if not inside:
            continue
        if line.startswith("- "):
            bullets.append((number, line[2:].strip()))
        elif line.startswith((" ", "\t")) and bullets and line.strip():
            bullets[-1] = (bullets[-1][0], bullets[-1][1] + " " + line.strip())
    return Rule(name=name, text=text, globs=globs, bullets=bullets)


def rules_at(git: Git, commit: str, files: Optional[Sequence[str]] = None) -> List[Rule]:
    files = files if files is not None else git.files(commit)
    out = []
    for path in files:
        if path.startswith(".claude/rules/") and path.endswith(".md") and path.count("/") == 2:
            out.append(parse_rule(path.rsplit("/", 1)[1][:-3], git.text(commit, path) or ""))
    return out


PATH_WORD = re.compile(r"[\w.*/-]*[\w*]\.(?:py|ts|tsx|js|mjs|css|json|yaml|yml|toml|sh|md|conf|html|sql|bat|"
                       r"command|ps1|txt|env|example)\b|[\w.-]+(?:/[\w.*-]+)+/?")


def named_files(text: str, tracked: Sequence[str], by_base: Optional[Dict[str, List[str]]] = None) -> List[str]:
    """The tracked files a text names: by path (`deploy/vps.sh`), by a glob or folder (`deploy/monitoring/`), or
    by a file name that only one tracked file has (`metrics.py`)."""
    tracked_set = set(tracked)
    if by_base is None:
        by_base = {}
        for p in tracked:
            by_base.setdefault(p.rsplit("/", 1)[-1], []).append(p)
    out: List[str] = []
    for m in PATH_WORD.finditer(text):
        word = m.group(0).split("::", 1)[0].strip("./") if not m.group(0).startswith("./") else m.group(0)[2:]
        word = word.rstrip(".,;:)")
        if not word or word.startswith(("http", "www.")):
            continue
        if word in tracked_set:
            out.append(word)
        elif "*" in word:
            rx = map_regex(word)
            out += [p for p in tracked if rx.match(p)]
        elif "/" in word and m.group(0).endswith("/"):  # a folder, written with its slash
            prefix = word.rstrip("/") + "/"
            out += [p for p in tracked if p.startswith(prefix)]
        elif "/" not in word and len(by_base.get(word, [])) == 1:  # a file name only one tracked file has
            out += by_base[word]
    seen, unique = set(), []
    for p in out:
        if p not in seen:
            seen.add(p)
            unique.append(p)
    return unique


LANGUAGES = {".py": "python", ".ts": "typescript", ".tsx": "typescript", ".js": "javascript", ".mjs": "javascript",
             ".css": "css", ".sh": "shell", ".yaml": "config", ".yml": "config", ".json": "data", ".toml": "config",
             ".conf": "config", ".html": "html", ".sql": "sql", ".md": "docs"}


def language(path: str) -> str:
    base = path.rsplit("/", 1)[-1]
    if base == "Dockerfile":
        return "config"
    return LANGUAGES.get(os.path.splitext(base)[1], "other")


# ---------------------------------------------------------------- where the tool writes

def private_dir(path: str, create: bool = True) -> str:
    """The absolute folder to write into, or Refused when it lies in a repository's tracked tree. A folder outside
    every repository, or one its repository ignores (`local/`), is fine."""
    if not path:
        raise Refused("no folder given")
    # the real path: a junction or a link under an ignored folder may lead into the tracked tree
    target = os.path.realpath(os.path.abspath(path))
    probe = target
    while not os.path.isdir(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    result = subprocess.run(["git", "-C", probe, "rev-parse", "--show-toplevel"], capture_output=True,
                            encoding="utf-8", errors="replace")
    if result.returncode == 0 and result.stdout.strip():
        top = os.path.abspath(result.stdout.strip())
        rel = os.path.relpath(target, top).replace(os.sep, "/")
        if rel == "." or rel.startswith(".."):
            raise Refused(f"refused: {target} is a repository's top folder; write outside it or under its local/")
        # ignored by the patterns alone (--no-index), and holding no tracked file (a file added with -f under an
        # ignored folder is tracked all the same): two checks, each with its own refusal
        ignored = subprocess.run(["git", "-C", top, "check-ignore", "-q", "--no-index", rel + "/"],
                                 capture_output=True)
        tracked = subprocess.run(["git", "-C", top, "ls-files", "--", rel], capture_output=True,
                                 encoding="utf-8", errors="replace").stdout.strip()
        if ignored.returncode != 0 or tracked:
            raise Refused(f"refused: {target} lies in the tracked tree of the repository {top}; the repository "
                          "is public: write outside it or into a folder it ignores (local/)")
    if create:
        os.makedirs(target, exist_ok=True)
    return target


def plain_id(value: str) -> str:
    """An id used as a folder or file name: letters, digits and hyphens only, or Refused."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", value or ""):
        raise Refused(f"refused: {value!r} is not an id (letters, digits and hyphens only)")
    return value


def write_text(folder: str, name: str, text: str) -> str:
    path = os.path.join(folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text if text.endswith("\n") else text + "\n")
    return path


def write_json(folder: str, name: str, data) -> str:
    return write_text(folder, name, json.dumps(data, ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- output

def table(header: Sequence[str], rows: Iterable[Sequence], align: Optional[str] = None) -> List[str]:
    """A Markdown table; `align` a string of l and r per column."""
    rows = [[("" if c is None else str(c)).replace("|", "\\|").replace("\n", " ") for c in r] for r in rows]
    align = align or "l" * len(header)
    out = ["| " + " | ".join(header) + " |",
           "|" + "|".join("---:" if a == "r" else "---" for a in align) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return out


def tokens(n_bytes: int, per_token: float = BYTES_PER_TOKEN) -> int:
    return int(round(n_bytes / per_token))


def utf8_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def percentile(values: Sequence[float], q: float) -> float:
    """The q-th percentile (0-100) by linear interpolation; 0 for no values."""
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * q / 100.0
    lo = int(k)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)
