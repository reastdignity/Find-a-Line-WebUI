"""The commands `places` and `packet` of tools/review_units.py (docs/code-review/spec.md, sections 3.4, 3.5, 5.2 and
5.3). Run through tools/review_units.py; standard library only.

**places SWEEP** lists the places of a sweep of docs/code-review/sweeps.md at a commit, as file, function and line,
grouped into parts one run can judge: `--parts K`, or `--per-run N`; by default as many parts as the sweep's
"Runs" in sweeps.md (SW1 by the groups of rule files its "Runs" names). The signatures (`SIGNATURES`) are searches
over the syntax tree of the Python files outside tests/ and docs/ and over the viewer's code; each says what it
searches and, where sweeps.md describes the places only in words, that it is the closest search that can be stated
("closest"). The six sweeps whose places are a chain (SW3, FL1, FL5, FL6, FL9, FL11) take the chain the
coordinator wrote (`--chain FILE`: JSON, a list of {file, function, line}, or lines `file | function | line`);
FL12 gets one line: its places come from measuring the pages. `--out DIR` writes `<sweep>.json` and `<sweep>.md`
(the packet reads the JSON from `<private>/places/`). With `--since C --picked A,B` only the late places of
section 3.13 (tools/review_changed.py).

**packet ID --private DIR** writes `packets/<ID>/` under the private folder with the files of section 5.2, for a unit
(`S2`), a half (`W1a`) or a sweep's part (`SW2p1`), and for the catch-up's ids (`late-W2a`, `late-web`,
`late-SW6`) also `late.md`: `job.md`, `outline.md`, for a sweep `places.md`, `digest.md` (and `digest-more.md`),
`leads.json`, `verdicts.md`, `calls.md`, `tests.md`, `pairs.md`, `candidates.json`. For a unit or a half, job.md and
outline.md give per file the entries the reader counts as `<all>` (review_common.counted_entries, what `validate`
checks against) and job.md the number of files (the closing line's `files=`); for a read of late code job.md gives
the numbers `validate --late` counts (`job_files`: the files with late code and their late functions and blocks,
or, where it reads the unit whole, the files with entries and their entries).
- **The digest** (spec.md, items 36 and 40): a unit, a half and a read of late code (`late-W2a`) get their area's
  `digest/<area>.md` as digest.md and, where it exists, `digest/<area>-more.md` (what the cap left out) as
  digest-more.md. A sweep's part (`SW2p1`) and a run of late places (`late-web`, `late-web-p2`, `late-SW6`; the user,
  2026-12-15: "Same as a sweep part") get in digest.md the items of their areas' two files that concern their places
  (`digest_matcher`: an item names a place's file by path, glob, folder or a base name one tracked file has, its
  module in a dotted name, or a place's function by its qualified name or by its own name where that holds an
  underscore or a capital), and in digest-more.md every other item of those files, in the same form, under a first
  line that says what the file is (the user, 2026-12-15: "Carry the rest to search"); each item in one of the two,
  once, with every line up to the next item (`digest_items`: only the head lines before the first item and blank
  lines are not carried). `--digest-matched-only` leaves the others out (as before 2026-12-15, for a check). No
  digest file of the areas: no digest-more.md.
- **The leads** (item 38): only those of the tools that stay in packets (`PACKET_LEADS`: tsc and jscpd whole, ruff's
  C901, PLR0911, PLR0912, PLR0913, PLR0915, F402, B020, B018, F811); `--all-leads` gives every lead, for a check.
  For a sweep's part and a run of late places only the leads in the function that holds a place, within
  MODULE_LEAD_LINES (5) lines of a place outside any function, anywhere in a file that is a place as a whole (FL7's,
  a tool server's, a file whose outline is not read or could not be made: `place_spans`). candidates.json is not
  filtered. The printed line gives the leads kept and, for these two kinds, the digest items kept and the number
  that went into digest-more.md.
It reads, where they exist, the private
folder's `digest/<area>.md`, `leads/<unit>.json` (lists of {file, line, tool, rule, text}), `verdicts/*.json`
(lists of {file, function, line, sweep, verdict, why}), `places/<sweep>.json` (the output of `places --out`),
`unused/unused.json` (the output of `unused --out`) and, for the catch-up, `late/changed.json` (the output of
`changed --picked --out`), `cards/<unit>.md` and `findings/<unit>*.json`; a missing input gives a file that says so.
"""

import ast
import json
import math
import os
import re
import sys
from collections import defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import review_common as rc  # noqa: E402

CHAIN_SWEEPS = ("SW3", "FL1", "FL5", "FL6", "FL9", "FL11")
MEASURED_SWEEPS = ("FL12",)
WRITE_MODES = ("w", "wb", "w+", "wt", "a", "ab", "x", "xb", "r+", "rb+", "r+b", "a+")
MODULE_OPENS = ("io", "gzip", "bz2", "lzma", "codecs", "rasterio", "tarfile", "zipfile", "builtins", "np", "numpy")
ROUND = ("ceil", "floor", "round", "rint", "trunc")
SUBPROCESS = ("run", "Popen", "check_output", "check_call", "call")
HTTP = ("get", "post", "head", "put", "delete", "request", "urlopen")
ROUTE_VERBS = ("get", "post", "put", "delete", "patch", "websocket", "api_route", "route", "middleware",
               "exception_handler")
GUARD_NAMES = re.compile(r"clean_error|clean_url|commonpath|is_relative_to|relative_to|realpath|escape|owner|"
                         r"require_|_allowed|check_access|can_")


# ---------------------------------------------------------------- the catalogue

def sweeps_catalogue(path: str) -> Dict[str, dict]:
    """{id: {title, runs, runs_text}} of sweeps.md, in its order."""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        raise rc.Refused(f"cannot read the sweeps' catalogue {path}: {e.strerror}")
    out: Dict[str, dict] = {}
    current, in_runs = None, False
    for line in text.splitlines():
        m = re.match(r"^### ((?:SW|FL)\d+): (.*)$", line)
        if m:
            current, in_runs = m.group(1), False
            out[current] = {"title": m.group(2).strip(), "runs": 1, "runs_text": ""}
            continue
        m = re.match(r"^- \*\*Runs:\*\* (\d+)(.*)$", line)
        if m and current:
            out[current]["runs"] = int(m.group(1))
            out[current]["runs_text"] = m.group(2)
            in_runs = True
        elif in_runs and line.startswith("  ") and current:
            out[current]["runs_text"] += " " + line.strip()  # the bullet goes on
        else:
            in_runs = False
    return out


def default_sweeps(git: rc.Git) -> str:
    return os.path.join(git.top, "docs", "code-review", "sweeps.md")


# ---------------------------------------------------------------- the searches

def _name(node: ast.AST) -> str:
    try:
        return ast.unparse(node)
    except Exception:  # noqa: BLE001 - a node the unparser cannot write
        return ""


def _has_product(node: ast.AST) -> bool:
    return any(isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Mult, ast.Div, ast.FloorDiv)) for n in ast.walk(node))


def python_hits(source: str, path: str) -> List[Tuple[str, int, str]]:
    """(kind, line, text) of every spot of a Python file that a signature can ask for."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return []
    out: List[Tuple[str, int, str]] = []
    add = lambda kind, node, text="": out.append((kind, node.lineno, text[:120]))  # noqa: E731
    writers: set = set()  # the calls that open a file for writing (SW2)
    pending: List[Tuple[str, ast.Call, str]] = []  # dumps and array writes: kept unless into a handle seen here
    for node in tree.body:  # module-level state
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            value = node.value
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = [_name(t) for t in targets]
            func = _name(value.func) if isinstance(value, ast.Call) else ""
            if func in ("threading.Lock", "threading.RLock", "threading.local", "multiprocessing.Lock"):
                add("module_lock", node, ", ".join(names))
            elif isinstance(value, (ast.Dict, ast.List, ast.Set)) or func in (
                    "dict", "list", "set", "collections.defaultdict", "defaultdict", "collections.OrderedDict",
                    "OrderedDict", "collections.deque", "deque"):
                kind = "module_constant" if all(n.isupper() for n in names if n) else "module_container"
                add(kind, node, ", ".join(names))
            if "MIGRATIONS" in names:
                add("migrations", node, "MIGRATIONS")
    in_async: Dict[int, bool] = {}
    for fn in ast.walk(tree):
        if isinstance(fn, ast.AsyncFunctionDef):
            for n in ast.walk(fn):
                in_async[id(n)] = True
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for d in fn.decorator_list:
                dname = _name(d.func if isinstance(d, ast.Call) else d)
                last = dname.rsplit(".", 1)[-1]
                if last in ("lru_cache", "cache", "cached_property"):
                    add("decorator_cache", fn, f"@{dname} {fn.name}")
                if isinstance(d, ast.Call) and last in ROUTE_VERBS and "." in dname:
                    add("route", fn, f"@{dname} {fn.name}")
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            kind = "bare" if node.type is None else _name(node.type)
            if kind in ("Exception", "BaseException", "bare"):
                add("except_broad", node, f"except {kind}")
            elif "ValueError" in kind:
                add("except_valueerror", node, f"except {kind}")
        elif isinstance(node, ast.Global):
            add("global", node, "global " + ", ".join(node.names))
        elif isinstance(node, (ast.While, ast.For)):
            calls = [_name(c.func) for c in ast.walk(node) if isinstance(c, ast.Call)]
            if any(c.endswith("sleep") for c in calls) and any(isinstance(n, ast.Try) for n in ast.walk(node)):
                add("retry_loop", node, "a loop that sleeps and retries")
            if any(c.endswith(("_get", "requests.get", "session.get", ".get_bytes")) or "urlopen" in c for c in calls):
                add("download_loop", node, "a loop of requests")
        elif isinstance(node, ast.Raise) and node.exc is not None:
            text = _name(node.exc)
            if any(isinstance(n, ast.JoinedStr) for n in ast.walk(node.exc)) and (
                    "url" in text.lower() or re.search(r"\{(e|err|error|exc)\b", text)):
                add("raise_url", node, text)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            for m in re.finditer(r"CREATE TABLE[^(]*", node.value):  # one place per table, at its own line
                out.append(("create_table", node.lineno + node.value[:m.start()].count("\n"), m.group(0)[:120]))
            if node.value.endswith((".part", ".tmp")):
                add("part_file", node, node.value)
        elif isinstance(node, ast.Call):
            func = _name(node.func)
            last = func.rsplit(".", 1)[-1]
            keywords = {k.arg for k in node.keywords}
            if last in ("open", "ZipFile", "open_memmap", "memmap", "NamedTemporaryFile", "OSFile"):
                # the mode: the second argument of a module's open (open, io/gzip/bz2/lzma/codecs/rasterio.open,
                # ZipFile, Arrow's OSFile), the first of a path's method (Path.open("w")), or the keyword.
                # An anonymous tempfile.TemporaryFile is left out: no other process or run can meet it.
                head = func.split(".", 1)[0]
                by_module = func == "open" or head in MODULE_OPENS or last in ("ZipFile", "open_memmap", "memmap",
                                                                              "OSFile")
                index = 1 if by_module else 0
                mode, given, named = None, None, False
                if len(node.args) > index:
                    given = node.args[index]
                for k in node.keywords:
                    if k.arg == "mode":
                        given, named = k.value, True
                if isinstance(given, ast.Constant):
                    mode = given.value
                if last == "NamedTemporaryFile":
                    if not (isinstance(mode, str) and "r" in mode and "+" not in mode):
                        add("temp_file", node, func)
                        writers.add(id(node))
                elif isinstance(mode, str) and mode in WRITE_MODES + ("w+b", "wb+", "a+b"):
                    add("write_open", node, f"{func}(..., {mode!r})")
                    writers.add(id(node))
                elif given is not None and not isinstance(given, ast.Constant) and last == "open" and \
                        (by_module or named):
                    add("write_open", node, f"{func}(..., mode={_name(given)[:30]}): a mode set at run time")
                    writers.add(id(node))
            if func in ("tempfile.mkstemp", "mkstemp"):
                add("temp_file", node, func)
            if last in ("tofile", "to_csv", "to_parquet", "to_feather", "savetxt", "write_table", "write_feather",
                        "new_file", "new_stream", "RecordBatchFileWriter", "RecordBatchStreamWriter") and \
                    isinstance(node.func, ast.Attribute):
                pending.append(("array_write", node, func))
            if func in ("shutil.copy", "shutil.copy2", "shutil.copyfile", "shutil.copytree"):
                add("copy", node, func)
            if func in ("gdal.Translate", "gdal.Warp", "gdal.BuildVRT") or last in ("Create", "CreateCopy") and \
                    "driver" in func.lower():
                add("raster_write", node, func)
            if last in ("write_text", "write_bytes"):
                add("write_text", node, func)
            if func in ("os.replace", "os.rename", "shutil.move", "Path.replace") or (
                    last in ("replace", "rename") and isinstance(node.func, ast.Attribute) and len(node.args) == 1
                    and "path" in func.lower()):
                add("replace", node, func)
            if func in ("os.remove", "os.unlink", "shutil.rmtree") or last == "unlink":
                add("remove", node, func)
            if func in ("json.dump", "pickle.dump", "np.save", "np.savez", "np.savez_compressed", "numpy.save"):
                pending.append(("dump", node, func))
            if func in ("pickle.load", "pickle.loads"):
                add("pickle_load", node, func)
            if last in ROUND and (func == last or func.startswith(("math.", "np.", "numpy."))) or func == "int":
                if node.args and _has_product(node.args[0]):
                    add("round_product", node, _name(node))
            if func.startswith("subprocess.") and last in SUBPROCESS:
                add("subprocess", node, func + ("" if "timeout" in keywords or last == "Popen" else " (no timeout=)"))
            if func in ("net._get", "_get") or last in ("_get", "get_bytes", "read_range"):
                add("net_get", node, func)
            if last in HTTP and any(p in func for p in ("requests", "session", "servicecounts", "urllib")):
                add("http", node, func + ("" if "timeout" in keywords else " (no timeout=)"))
            if last in ("execute", "executescript", "executemany"):
                if node.args and isinstance(node.args[0], (ast.JoinedStr, ast.BinOp)) or (
                        node.args and isinstance(node.args[0], ast.Call) and _name(node.args[0].func).endswith(
                            "format")):
                    add("sql_built", node, func)
            if func == "sqlite3.connect":
                add("sqlite_connect", node, func)
            if last in ("clean_error", "clean_url"):
                add("clean", node, func)
            if func in ("glob.glob", "glob.iglob") or last in ("glob", "rglob"):
                add("glob", node, func)
            if last in ("commonpath", "is_relative_to", "relative_to", "samefile", "normcase", "realpath"):
                add("path_check", node, func)
            if last in ("extract", "extractall") or func in ("zipfile.ZipFile", "tarfile.open") or (
                    last in ("open", "read") and "zip" in func.lower()):
                add("archive", node, func)
            if func in ("Image.open", "PIL.Image.open", "imageio.imread", "rasterio.open", "gdal.Open") or \
                    last in ("imread", "decode_image"):
                add("image", node, func)
            if last in ("iter_content", "iter_lines") or (last == "read" and re.search(r"resp|response|\br\b", func)):
                add("body_read", node, func)
            if last in ("fromstring", "parse", "XML", "iterparse") and re.search(r"ET|etree|ElementTree|minidom|xml",
                                                                                func):
                add("xml", node, func)
            if func == "urljoin" or last == "urljoin":
                add("url_join", node, func)
            if func in ("os.path.join",) and any(not isinstance(a, ast.Constant) for a in node.args[1:]):
                add("path_join", node, _name(node)[:80])
            if func.startswith(("hashlib.", "secrets.", "uuid.")) or last in ("token_urlsafe", "token_hex"):
                add("ident", node, func)
            if last in ("info", "warning", "error", "exception", "debug", "critical") and re.match(
                    r"(log|logger|logging|_log)\b", func) and any(isinstance(a, ast.JoinedStr) for a in node.args):
                add("log_fstring", node, func)
            if GUARD_NAMES.search(last):
                add("guard_call", node, func)
            if in_async.get(id(node)) and (func in ("time.sleep",) or func.startswith(("requests.", "subprocess."))):
                add("blocking_in_async", node, func)
    # SW2: one place per file written. A dump or an array write into a handle that a write-mode open of the same
    # function made (`with open(p, "wb") as f: a.tofile(f)`) is that open's write, not a place of its own.
    parent = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent[id(child)] = node

    def scope(node):
        while id(node) in parent:
            node = parent[id(node)]
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Module)):
                return id(node)
        return id(node)

    # every binding of a name in a function, by line: (line, whether a write-mode open the search lists bound it)
    bindings: Dict[Tuple[int, str], List[Tuple[int, bool]]] = defaultdict(list)
    for node in ast.walk(tree):
        if isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if isinstance(item.optional_vars, ast.Name):
                    bindings[(scope(node), item.optional_vars.id)].append(
                        (node.lineno, id(item.context_expr) in writers))
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                for name in ast.walk(target):
                    if isinstance(name, ast.Name):
                        bindings[(scope(node), name.id)].append(
                            (node.lineno, getattr(node, "value", None) is not None and id(node.value) in writers))
        elif isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
            for name in ast.walk(node.target):
                if isinstance(name, ast.Name):
                    bindings[(scope(node), name.id)].append((getattr(node, "lineno", 0), False))

    def into_handle(call, arg) -> bool:
        """The argument is a name whose last binding before the call is a write-mode open of the same function."""
        if not isinstance(arg, ast.Name):
            return False
        before = [b for b in bindings.get((scope(call), arg.id), []) if b[0] <= call.lineno]
        return bool(before) and max(before)[1]

    for kind, node, text in pending:
        args = list(node.args) + [k.value for k in node.keywords]
        if any(into_handle(node, a) for a in args):
            continue
        add(kind, node, text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.keyword)):
            names = [node.arg] if isinstance(node, ast.keyword) else [_name(t) for t in node.targets]
            if any(n and n.rsplit(".", 1)[-1].lower() in ("box", "boxes", "bbox", "bounds", "region", "regions")
                   for n in names) and path.startswith("sources/catalogue/"):
                add("box", node if hasattr(node, "lineno") else node.value, names[0] or "")
    return out


TS_PATTERNS = {
    "html_sink": re.compile(r"\b(innerHTML|outerHTML|insertAdjacentHTML|dangerouslySetInnerHTML|document\.write)\b"),
    "fetch": re.compile(r"\bfetch\s*\("),
    "listener": re.compile(r"\baddEventListener\s*\("),
    "timer": re.compile(r"\b(setTimeout|setInterval|requestAnimationFrame)\s*\("),
    "storage": re.compile(r"\b(localStorage|sessionStorage|indexedDB)\b"),
    "url_state": re.compile(r"\b(location\.(hash|search|href)|history\.(pushState|replaceState)|URLSearchParams)\b"),
    "ts_round": re.compile(r"\bMath\.(round|floor|ceil|trunc)\s*\(([^()]*[*/][^()]*)\)"),
}


def ts_hits(source: str) -> List[Tuple[str, int, str]]:
    out = []
    for number, line in enumerate(source.splitlines(), 1):
        s = line.strip()
        if s.startswith(("//", "*", "/*")):
            continue
        for kind, rx in TS_PATTERNS.items():
            m = rx.search(line)
            if m:
                out.append((kind, number, s[:120]))
    return out


# a signature: (the kinds it takes, which files, what it searches, whether sweeps.md says it only in words)
SIGNATURES: Dict[str, dict] = {
    "SW1": {"kinds": ("bullet",), "what": "the bullets under \"Must stay in sync\" of the rule files", "closest": False},
    "SW2": {"kinds": ("write_open", "write_text", "dump", "replace", "temp_file", "array_write", "copy",
                      "raster_write"),
            "what": "every write of a file by these calls: open, Path.open, ZipFile, np.lib.format.open_memmap and "
                    "np.memmap in a write mode (or a mode set at run time), write_text/write_bytes, json.dump/"
                    "pickle.dump/np.save*, tempfile's NamedTemporaryFile/mkstemp, ndarray.tofile and the table "
                    "writers (to_csv, to_parquet, savetxt, Arrow's file and stream writers, write_table), shutil's "
                    "copies, GDAL's Translate/Warp/Create, os.replace/os.rename/shutil.move",
            "closest": "one place per file written: a dump or an array write into a handle the same function opened "
                       "for writing is that open's place; an anonymous tempfile.TemporaryFile is left out (no other "
                       "process or run can read it); "
                       "not seen: a write through a helper that takes an open file or a path under another name, "
                       "an image's or a library's own save method, a file written by a subprocess, SQLite's files "
                       "(FL4's); the readers of each file are the agent's to find; the tools are all listed, where "
                       "sweeps.md keeps only those that write the cache, a mirror or stored data"},
    "SW4": {"kinds": ("net_get", "body_read", "archive", "image"),
            "what": "net._get and range readers, reads of a response's body, archives, decoded images",
            "closest": "the calls by name; a body read through another name is not found"},
    "SW5": {"kinds": ("raise_url", "clean", "log_fstring"),
            "what": "raise with an f-string naming a URL or an inner error, clean_error/clean_url, log calls with "
                    "an f-string", "closest": "the writers of events, share links' tokens and the data server's "
                                              "request log are not a search: the agent adds them"},
    "SW6": {"kinds": ("except_broad", "except_valueerror"), "what": "except Exception or bare, and handlers of "
            "ValueError alone or in a tuple", "closest": "the tools are all listed: sweeps.md keeps those that "
                                                         "write data or run in CI"},
    "SW7": {"kinds": ("round_product", "ts_round"),
            "what": "ceil/floor/round/rint/trunc and int() over a product or quotient; Math.round/floor/ceil/"
                    "trunc of one in the viewer", "closest": "a product or quotient anywhere in the argument, not "
                                                             "only of coordinates, resolutions, lengths or steps"},
    "SW8": {"kinds": ("http", "subprocess", "retry_loop", "part_file"),
            "what": "HTTP calls, subprocess calls, loops that sleep and retry, .part and .tmp names",
            "closest": "GDAL's remote reads and the mirror's long fetches are not a search: the agent adds them"},
    "SW9": {"kinds": ("create_table", "ident"), "what": "CREATE TABLE, hashlib/secrets/uuid calls",
            "closest": "ids given to clients, cache keys and file names built from parameters, and the viewer's "
                       "keys are not a search: the agent adds them"},
    "SW10": {"kinds": ("module_container", "module_constant", "module_lock", "global", "decorator_cache"),
             "what": "module-level containers (lower-case and constants), module-level locks, global statements, "
                     "caches made by decorators",
             "closest": "the files the worker's slots share and the memory budget they share are not a search: "
                        "the agent adds them from the job queue's and the search's code"},
    "SW11": {"kinds": ("box",), "what": "assignments and keywords named box, boxes, bbox, bounds or region(s) in "
             "sources/catalogue/", "closest": "a box under another name is not found; the method is by data"},
    "SW12": {"kinds": ("guard_call",), "what": "calls of guards by name (clean_*, commonpath, is_relative_to, "
             "escape, owner, require_, can_)", "closest": "the guards by name; their bypasses are the agent's to "
                                                          "find from these places"},
    "SW13": {"kinds": ("replace", "remove", "glob", "path_check"),
             "what": "os.replace/os.rename/os.remove/shutil.rmtree, globs, path comparisons and containment checks",
             "closest": "a comparison of two paths as text is not found"},
    "FL2": {"kinds": ("route", "tool_server"), "what": "decorated route handlers, and the two tools that serve the "
            "app to the local network", "closest": False},
    "FL3": {"kinds": ("path_join", "url_join", "archive", "xml"),
            "what": "os.path.join of a variable, urljoin, archive members, XML parsing",
            "closest": "paths and URLs built from user input or remote data, by these calls only"},
    "FL4": {"kinds": ("sqlite_connect", "sql_built", "migrations", "pickle_load"),
            "what": "sqlite3.connect, execute with a built string, MIGRATIONS, pickle loads",
            "closest": "the readers of run files and of the cache's older encodings are not a search"},
    "FL7": {"kinds": ("deploy_file",), "what": "every file of the units the map gives to FL7", "closest": False},
    "FL8": {"kinds": ("html_sink", "fetch", "listener", "timer", "storage", "url_state"),
            "what": "the viewer's HTML sinks, fetch calls, listeners, timers, storage and URL state",
            "closest": "the API layer (the viewer's request helpers around fetch) is not a search: the agent "
                       "follows the fetch calls into it; requestAnimationFrame is counted with the timers"},
    "FL10": {"kinds": ("route", "blocking_in_async", "download_loop"),
             "what": "route handlers, blocking calls in async functions, loops of requests",
             "closest": "the bundles' modules by size come from the build's file list, not from this search"},
}
TOOL_SERVERS = ("tools/lan_app.py", "tools/device_page.py")
_HITS: Dict[Tuple[str, str], List[Tuple[str, int, str]]] = {}  # (commit, path): the hits, for many sweeps at once


def scanned_files(files: Sequence[str]) -> Tuple[List[str], List[str]]:
    """The Python files outside tests/ and docs/, and the viewer's code."""
    py = [p for p in files if p.endswith(".py") and not p.startswith(("tests/", "docs/"))]
    ts = [p for p in files if rc.is_viewer_code(p) and p.startswith("viewer/src/")]
    return py, ts


def find_places(git: rc.Git, commit: str, unit_map: dict, sweep: str, files: Optional[Sequence[str]] = None,
                chain: Optional[str] = None) -> Tuple[List[dict], str]:
    """The places of a sweep at a commit, sorted by file and line, and a note on what the search is."""
    files = list(files if files is not None else git.files(commit))
    if sweep in MEASURED_SWEEPS:
        return [], ("its places come from measuring the pages (tools/ui_metrics.py over the pages and states "
                    "tools/ui_shots.py knows), not from a search")
    if sweep in CHAIN_SWEEPS:
        if not chain:
            return [], "a chain: give the coordinator's chain with --chain FILE (no search finds its places)"
        rows, notes = read_chain(chain, git, commit, files)
        return rows, f"the chain of {chain}" + ("; " + "; ".join(notes) if notes else "")
    sig = SIGNATURES.get(sweep)
    if sig is None:
        raise rc.Refused(f"no such sweep: {sweep}")
    places: List[dict] = []
    if sweep == "SW1":
        for rule in rc.rules_at(git, commit, files):
            for line, text in rule.bullets:
                places.append({"file": f".claude/rules/{rule.name}.md", "function": None, "line": line,
                               "what": text[:120], "rule": rule.name})
        return places, sig["what"]
    if sweep == "FL7":
        of, _ = rc.owners(unit_map, files)
        units = {u["id"] for u in unit_map["units"] if u.get("read") == "FL7"}
        for path in files:
            if of.get(path) in units:
                places.append({"file": path, "function": None, "line": 1, "what": f"the file, of unit {of[path]}"})
        return places, sig["what"]
    py, ts = scanned_files(files)
    wanted = set(sig["kinds"])
    found: Dict[str, List[Tuple[str, int, str]]] = {}
    if wanted - set(TS_PATTERNS):
        for path in py:
            key = (commit, path)
            if key not in _HITS:
                _HITS[key] = python_hits(git.text(commit, path) or "", path)
            hits = [h for h in _HITS[key] if h[0] in wanted]
            if hits:
                found[path] = hits
    if wanted & set(TS_PATTERNS):
        for path in ts:
            key = (commit, path)
            if key not in _HITS:
                _HITS[key] = ts_hits(git.text(commit, path) or "")
            hits = [h for h in _HITS[key] if h[0] in wanted]
            if hits:
                found[path] = hits
    if "tool_server" in wanted:
        for path in TOOL_SERVERS:
            if path in files:
                found.setdefault(path, []).append(("tool_server", 1, "serves the app to the local network"))
    outlines, notes = rc.outlines(git, commit, list(found))
    for path in sorted(found):
        fns = outlines.get(path, [])
        for kind, line, text in sorted(found[path], key=lambda h: h[1]):
            fn = rc.innermost(fns, line)
            places.append({"file": path, "function": fn.name if fn else None, "line": line, "kind": kind,
                           "what": text})
    note = sig["what"] + (f"; closest search: {sig['closest']}" if sig["closest"] else "")
    if notes:
        note += "; " + "; ".join(notes)
    return places, note


def read_chain(path: str, git: rc.Git, commit: str, files: Sequence[str]) -> Tuple[List[dict], List[str]]:
    """A coordinator's chain: JSON (a list of {file, function, line} or of [file, function, line], or an object
    with such a list under `places`) or lines `file | function | line` (a table's rows whose first cell is a file
    of the commit). A row without a line gets the function's first line at the commit. Rows naming a file the
    commit lacks are left out and named in the notes; a chain that gives no place is refused."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    rows, notes = [], []
    tracked = set(files)
    try:
        data = json.loads(text)
    except ValueError:
        data = None
        for line in text.splitlines():
            cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
            if cells and cells[0] and (cells[0] in tracked or "/" in cells[0] or re.search(r"\.\w+$", cells[0])):
                rows.append({"file": cells[0], "function": cells[1] if len(cells) > 1 and cells[1] else None,
                             "line": int(cells[2]) if len(cells) > 2 and cells[2].isdigit() else None})
    if data is not None:
        items = data.get("places") if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise rc.Refused(f"refused: the chain {path} is JSON but holds no list of places")
        for item in items:
            if isinstance(item, dict) and item.get("file"):
                rows.append(dict(item))
            elif isinstance(item, (list, tuple)) and item:
                rows.append({"file": item[0], "function": item[1] if len(item) > 1 else None,
                             "line": item[2] if len(item) > 2 else None})
            else:
                notes.append(f"a row of the chain is not a place: {str(item)[:60]}")
    missing = sorted({r["file"] for r in rows if r["file"] not in tracked})
    if missing:
        notes.append(f"the chain names {len(missing)} files the commit lacks, left out: {', '.join(missing)}")
        rows = [r for r in rows if r["file"] in tracked]
    if not rows:
        raise rc.Refused(f"refused: the chain {path} gives no place of the commit" +
                         (f" ({'; '.join(notes)})" if notes else ""))
    outlines, _ = rc.outlines(git, commit, sorted({r["file"] for r in rows}))
    out = []
    for r in rows:
        if r.get("line") is None and r.get("function"):
            fn = next((f for f in outlines.get(r["file"], []) if f.name == r["function"] or
                       f.name.endswith("." + r["function"])), None)
            r["line"] = fn.start if fn else None
        r.setdefault("what", "a step of the chain")
        out.append(r)
    return out, notes


def group(places: List[dict], parts: int) -> List[List[dict]]:
    """Places (sorted by file and line) into `parts` runs of about equal size: each cut moved to the nearest
    boundary between two files within a quarter of a part, so a file's places stay together where they can."""
    if not places:
        return []
    places = sorted(places, key=lambda p: (p["file"], p.get("line") or 0))
    n = len(places)
    parts = max(1, min(parts, n))
    size = n / parts
    window = max(1, int(size / 4))
    cuts = [0]
    for i in range(1, parts):
        lo, hi = cuts[-1] + 1, n - (parts - i)  # every part keeps at least one place
        ideal = min(max(int(round(i * size)), lo), hi)
        best = ideal
        for d in range(window + 1):
            hit = next((j for j in (ideal - d, ideal + d) if lo <= j <= hi and
                        places[j - 1]["file"] != places[j]["file"]), None)
            if hit is not None:
                best = hit
                break
        cuts.append(best)
    cuts.append(n)
    return [places[a:b] for a, b in zip(cuts, cuts[1:]) if b > a]


def sw1_groups(places: List[dict], runs_text: str) -> List[List[dict]]:
    """SW1's parts by the groups of rule files its "Runs" names: `(line-test with search-pipeline; run-files; ...)`."""
    inner = re.search(r"\((.*)\)", runs_text or "")
    names = {p["rule"] for p in places}
    groups = []
    if inner:
        for chunk in inner.group(1).split(";"):
            rules = [w for w in re.findall(r"[a-z0-9-]+", chunk) if w in names]
            if rules:
                groups.append(rules)
    seen = {r for g in groups for r in g}
    rest = sorted(names - seen)
    if rest:
        groups.append(rest)
    return [[p for p in places if p["rule"] in g] for g in groups if any(p["rule"] in g for p in places)]


def places_data(git: rc.Git, commit: str, unit_map: dict, sweep: str, catalogue: Dict[str, dict], args) -> dict:
    if sweep not in catalogue:
        raise rc.Refused(f"no such sweep in sweeps.md: {sweep} (it has {', '.join(catalogue)})")
    places, note = find_places(git, commit, unit_map, sweep, chain=getattr(args, "chain", None))
    runs = catalogue[sweep]["runs"]
    if getattr(args, "per_run", None):
        k = math.ceil(len(places) / args.per_run) if places else 0
        parts = group(places, k)
    elif getattr(args, "parts", None):
        parts = group(places, args.parts)
    elif sweep == "SW1":
        parts = sw1_groups(places, catalogue[sweep]["runs_text"])
    else:
        parts = group(places, runs)
    return {"sweep": sweep, "title": catalogue[sweep]["title"], "commit": commit, "search": note,
            "runs_in_sweeps_md": runs, "places": len(places),
            "parts": [{"id": f"{sweep}p{i}", "places": rows} for i, rows in enumerate(parts, 1)]}


def places_markdown(data: dict) -> List[str]:
    out = [f"# {data['sweep']}: {data['title']}", "", f"Commit {data['commit'][:10]}. {data['places']} places in "
           f"{len(data['parts'])} parts (sweeps.md: {data['runs_in_sweeps_md']} runs).", f"Search: {data['search']}."]
    if data.get("late"):
        out.append(f"Late places only: {data['late']}.")
    for part in data["parts"]:
        out += ["", f"## {part['id']}: {len(part['places'])} places", ""]
        out += rc.table(["file", "function", "line", "what"] + (["sweeps"] if data.get("late") else []),
                        [[p["file"], p.get("function") or "", p.get("line") or "", p.get("what", "")]
                         + ([", ".join(p.get("sweeps", []))] if data.get("late") else [])
                         for p in part["places"]], "llrl" + ("l" if data.get("late") else ""))
    return out


def cmd_places(args) -> int:
    git = rc.Git(args.repo)
    commit = git.resolve(args.commit or "HEAD")
    unit_map = rc.load_map(args.map or rc.default_map(git))
    catalogue = sweeps_catalogue(args.sweeps or default_sweeps(git))
    rc.plain_id(args.sweep)
    out_dir = rc.private_dir(args.out) if args.out else None
    if args.since:
        import review_changed
        data = review_changed.late_places(git, commit, unit_map, args.sweep, catalogue, args)
    else:
        data = places_data(git, commit, unit_map, args.sweep, catalogue, args)
    text = "\n".join(places_markdown(data))
    print(text)
    if out_dir:
        print("written", rc.write_json(out_dir, f"{args.sweep}.json", data))
        print("written", rc.write_text(out_dir, f"{args.sweep}.md", text))
    return 0


# ---------------------------------------------------------------- the packet

def _read_json(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- what of the leads and the digest a packet carries

# the tools whose leads stay in readers' packets (spec.md, item 38): every lead of the viewer's compiler (its unused
# flags) and of jscpd; of ruff the complexity numbers and four rare rules. `packet --all-leads` gives every lead.
PACKET_LEADS: Dict[str, Optional[Tuple[str, ...]]] = {
    "tsc": None,
    "jscpd": None,
    "ruff": ("C901", "PLR0911", "PLR0912", "PLR0913", "PLR0915", "F402", "B020", "B018", "F811"),
}
MODULE_LEAD_LINES = 5  # a place outside any function: the leads within this many lines of its line
WHOLE_FILE_SWEEPS = ("FL7",)  # sweeps whose place is a whole file


def on_short_list(lead: dict) -> bool:
    """Whether a lead is of the tools that stay in packets (PACKET_LEADS)."""
    tool = lead.get("tool")
    if tool not in PACKET_LEADS:
        return False
    rules = PACKET_LEADS[tool]
    return rules is None or lead.get("rule") in rules


def place_spans(places: Sequence[dict], outlines: Dict[str, List[rc.Fn]], sweep: Optional[str],
                unmade: Sequence[str] = ()) -> Dict[str, List[Tuple[int, int]]]:
    """{file: [(first, last)]}: the lines whose leads concern a sweep part's places. A place in a function: that
    function's whole range (the function the place names that holds its line, else the innermost function at its
    line); a place outside any function: its line and MODULE_LEAD_LINES lines on each side; a whole file (a place of
    FL7, a tool server's place, a file the outline does not read, or one whose outline could not be made:
    `unmade`): every line."""
    spans: Dict[str, List[Tuple[int, int]]] = defaultdict(list)
    whole = (1, 10 ** 9)
    for p in places:
        path, line, name = p.get("file"), p.get("line"), p.get("function")
        fns = outlines.get(path)
        if fns is None or path in unmade or sweep in WHOLE_FILE_SWEEPS or \
                set(p.get("sweeps") or ()) & set(WHOLE_FILE_SWEEPS) or p.get("kind") == "tool_server":
            spans[path].append(whole)
            continue
        fn = None
        if name:
            named = [f for f in fns if f.is_function and (f.name == name or f.name.endswith("." + name))]
            fn = next((f for f in named if line and f.start <= line <= f.end), None) or \
                (named[0] if named and not line else None)
        if fn is None and line and name:
            fn = rc.innermost(fns, line)
        if fn is not None:
            spans[path].append((fn.start, fn.end))
        elif line:
            spans[path].append((max(1, line - MODULE_LEAD_LINES), line + MODULE_LEAD_LINES))
    return spans


def in_spans(spans: Dict[str, List[Tuple[int, int]]], path: str, line: Optional[int]) -> bool:
    if path not in spans:
        return False
    return not line or any(a <= line <= b for a, b in spans[path])


DIGEST_ITEM = re.compile(r"^\s*(?:[-*]\s+)?[`*]*[KDPX]-[A-Za-z0-9][\w-]*")


def digest_items(text: str) -> Tuple[List[str], List[str]]:
    """(the lines before the first item, the items) of a digest file. An item is a line that begins with a digest id
    (K-, D-, P-, X-; after a bullet, backticks or stars), with every line after it up to the next item: an indented
    line that runs on, and also a line that is neither indented nor an item (a continuation left unindented, a
    `## heading` between items), which goes with the item above it and lands in the same file. A line that begins
    with an id is a new item only where it is indented no more than the item above; indented deeper (`  - D-x-2` under
    `D-x-1`) it runs on. Blank lines are not kept; a byte-order mark before the first line is dropped. So every line
    after the first item that is not blank is in exactly one item."""
    if text.startswith("\ufeff"):
        text = text[1:]
    head: List[str] = []
    items: List[str] = []
    depth = 0  # the indentation of the current item's first line
    for line in text.splitlines():
        indent = len(line) - len(line.lstrip())
        if DIGEST_ITEM.match(line) and (not items or indent <= depth):
            items.append(line)
            depth = indent
        elif not items:
            head.append(line)
        elif line.strip():
            items[-1] += "\n" + line
    return head, items


def digest_matcher(places: Sequence[dict], tracked: Sequence[str]):
    """A test of a digest item: does it name one of the places? It does when it names a place's file (its path, a
    glob or folder that holds it, or its base name where only one tracked file has that name: review_common's
    named_files, as pairs.md reads a rule), the module of a Python place in a dotted name (`store.save`,
    `shop.store.save`, `shop/store.save`; not a file name such as `store.md`; not for a package's __init__.py), or a
    function of a place (its qualified name, `Cart.save`, as a whole word; its own name alone, `save_state`, only
    where that name holds an underscore or a capital after its first letter, is 4 characters or more and is no
    `__dunder__`, and not after a dot: `main` or `update` alone match nothing). Words are whole: no letter, digit or
    underscore on either side."""
    files = {p["file"] for p in places if p.get("file")}
    by_base: Dict[str, List[str]] = {}
    for path in tracked:
        by_base.setdefault(path.rsplit("/", 1)[-1], []).append(path)
    tails = "|".join(sorted({s[1:] for s in rc.FILE_SUFFIXES}, key=len, reverse=True))
    attr = rf"\.(?!(?:{tails})\b)[A-Za-z_]\w*"
    words: List[str] = []
    for path in sorted(files):
        if not path.endswith(".py") or path.endswith("__init__.py"):
            continue
        module = rc.module_name(path) or ""
        names = {module, module.rsplit(".", 1)[-1]} - {""}
        words += [rf"(?<![\w./]){re.escape(n)}{attr}" for n in sorted(names)]
        words.append(rf"(?<![\w./-]){re.escape(path[:-3])}{attr}")
    for name in sorted({p.get("function") for p in places if p.get("function")}):
        if "." in name:
            words.append(rf"(?<!\w){re.escape(name)}(?!\w)")
        short = name.rsplit(".", 1)[-1]
        if len(short) >= 4 and not (short.startswith("__") and short.endswith("__")) and \
                ("_" in short or re.search(r"[A-Z]", short[1:])):
            words.append(rf"(?<![\w.]){re.escape(short)}(?!\w|\.[A-Za-z])")
    pattern = re.compile("|".join(words)) if words else None

    def concerns(item: str) -> bool:
        if pattern is not None and pattern.search(item):
            return True
        return bool(files & set(rc.named_files(item, tracked, by_base)))
    return concerns


def job_files(git: rc.Git, commit: str, files: Sequence[str], outlines: Dict[str, List[rc.Fn]], notes: Sequence[str],
              half: Optional[dict], late: bool, late_row: Optional[dict]) -> List[str]:
    """job.md's files with the numbers the account's closing line takes, as `validate` counts them: for a unit or a
    half the files (`files=`, a data file too) and per file the entries to count (`<all>`); for a read of late code
    the files it gives a line (`files=`) and the late functions and blocks per file (`<late>`), or, read whole,
    the entries of the files that have entries."""
    whole = bool(late_row and late_row.get("whole"))
    late_by: Dict[str, int] = defaultdict(int)
    for x in (late_row or {}).get("late", []):
        late_by[x["file"]] += 1
    rows, entries = [], {}
    for path in files:
        n = rc.line_count(git.blob(commit, path))
        fns = outlines.get(path)
        if fns is None:
            count = "not code the outline reads, no entries"
        elif rc.outline_unmade(path, notes):
            count = "the outline could not be made: count its functions yourself"
        else:
            entries[path] = len(rc.counted_entries(fns, half))
            count = f"entries to count: {entries[path]}"
        if late and not whole:
            count = f"late functions and blocks: {late_by.get(path, 0)}"
        rows.append((f"- {path}: lines {half['start']}-{half['end']}" if half else f"- {path}: lines 1-{n}")
                    + f"; {count}")
    kind = "every function, method, nested function and class of the outline, a class one entry" + \
        (", those not marked (other half)" if half else "")
    if not late:
        return [f"Files: {len(files)} (your closing line's files={len(files)}). Per file, the entries to count are "
                f"your account's `<all>` ({kind}):"] + rows
    if whole:
        given = [p for p in files if entries.get(p)]
        return [f"Files: {len(files)}. Read whole: a line for each file with entries, {len(given)} (your closing "
                f"line's files={len(given)}); functions=<read>/{sum(entries.values())}, per file the entries to "
                f"count ({kind}):"] + rows
    given = [p for p in files if late_by.get(p)]
    return [f"Files: {len(files)}. A line for each file with late code, {len(given)} (your closing line's "
            f"files={len(given)}); functions=<read>/{sum(late_by.values())}, the late functions and blocks of "
            "late.md, per file:"] + rows


def count_line(fns: Sequence[rc.Fn], half: Optional[dict] = None) -> str:
    """The `<all>` of a file's line in a unit reader's account, as review_common.counted_entries counts it."""
    n = len(rc.counted_entries(fns, half))
    return (f"Entries to count: {n} (your account's `<file>: <read> of {n}`: every function, method, nested "
            "function and class below, a class one entry" + ("; not those marked (other half)" if half else "") + ")")


def outline_lines(path: str, fns: Sequence[rc.Fn], half: Optional[dict] = None, count: bool = False) -> List[str]:
    out = [f"## {path}" + (f" (your half: lines {half['start']}-{half['end']}; the whole file's outline)"
                           if half else ""), ""]
    if count:
        out += [count_line(fns, half), ""]
    if not fns:
        out.append("(no functions)")
    for fn in fns:
        indent = "  " * fn.name.count(".")
        mark = "" if rc.in_half(fn, half) else " (other half)"
        out.append(f"- {indent}{fn.start}-{fn.end} {fn.kind} `{fn.name}`{mark}: `{fn.signature}`"
                   + (f" ({fn.doc})" if fn.doc else ""))
    return out + [""]


def calls_lines(git: rc.Git, commit: str, files: Sequence[str], all_files: Sequence[str],
                outlines: Dict[str, List[rc.Fn]], limit: int = 150) -> List[str]:
    """What the unit's Python files call in other modules of the repository (signatures), and the places in other
    files that call the unit's functions; for the viewer, the modules imported across the unit's edge."""
    modules = {rc.module_name(p): p for p in all_files if p.endswith(".py") and not p.startswith("docs/")}
    own = {rc.module_name(p) for p in files if p.endswith(".py")}
    out = ["# Calls across the unit's edge", "", "## What the unit calls outside itself", ""]
    called: Dict[Tuple[str, str], List[str]] = defaultdict(list)
    for path in [p for p in files if p.endswith(".py")]:
        text = git.text(commit, path) or ""
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            continue
        names, aliases = {}, {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for a in node.names:
                    sub = f"{node.module}.{a.name}"
                    if sub in modules and sub not in own:  # `from core import alpha`: a module
                        aliases[a.asname or a.name] = sub
                    elif node.module in modules and node.module not in own:
                        names[a.asname or a.name] = (node.module, a.name)
            elif isinstance(node, ast.Import):
                for a in node.names:
                    if a.name in modules and a.name not in own:
                        aliases[a.asname or a.name] = a.name
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if isinstance(node.func, ast.Name) and node.func.id in names:
                called[names[node.func.id]].append(f"{path}:{node.lineno}")
            elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and \
                    node.func.value.id in aliases:
                called[(aliases[node.func.value.id], node.func.attr)].append(f"{path}:{node.lineno}")
    extra, _ = rc.outlines(git, commit, sorted({modules[m] for m, _ in called}))
    rows = []
    for (module, name), sites in sorted(called.items()):
        fn = next((f for f in extra.get(modules[module], []) if f.name == name), None)
        if fn:
            rows.append([f"{modules[module]}:{fn.start}", f"`{fn.signature}`", fn.doc, len(sites)])
    out += rc.table(["where", "signature", "first docstring line", "calls"], rows[:limit], "lllr") if rows else \
        ["(none found)"]
    if len(rows) > limit:
        out.append(f"... and {len(rows) - limit} more")
    out += ["", "## The places that call the unit", ""]
    callers = []
    public = {}
    for path in [p for p in files if p.endswith(".py")]:
        public[rc.module_name(path)] = {f.name for f in outlines.get(path, []) if f.is_function and "." not in f.name}
    for path in [p for p in all_files if p.endswith(".py") and p not in files and not p.startswith("docs/")]:
        text = git.text(commit, path) or ""
        if not any(m.rsplit(".", 1)[-1] in text for m in public if m):
            continue
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            continue
        names, aliases = {}, {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for a in node.names:
                    if f"{node.module}.{a.name}" in public:  # `from core import alpha`: a module of the unit
                        aliases[a.asname or a.name] = f"{node.module}.{a.name}"
                    elif node.module in public and a.name in public[node.module]:
                        names[a.asname or a.name] = (node.module, a.name)
            elif isinstance(node, ast.Import):
                for a in node.names:
                    if a.name in public:
                        aliases[a.asname or a.name] = a.name
        if not names and not aliases:
            continue
        fns = None
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            target = None
            if isinstance(node.func, ast.Name) and node.func.id in names:
                target = names[node.func.id]
            elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) and \
                    node.func.value.id in aliases and node.func.attr in public[aliases[node.func.value.id]]:
                target = (aliases[node.func.value.id], node.func.attr)
            if target:
                if fns is None:
                    fns, _ = rc.python_outline(text)
                fn = rc.innermost(fns, node.lineno)
                callers.append([path, fn.name if fn else "(module)", node.lineno, f"{target[0]}.{target[1]}"])
    callers.sort(key=lambda c: (c[0].startswith("tests/"), c))  # code first, then the tests
    out += rc.table(["file", "function", "line", "calls"], callers[:limit], "llrl") if callers else ["(none found)"]
    if len(callers) > limit:
        out.append(f"... and {len(callers) - limit} more")
    ts = [p for p in files if rc.is_viewer_code(p)]
    if ts:
        out += ["", "## The viewer: modules imported across the unit's edge", ""]
        rows = []
        for path in [p for p in all_files if rc.is_viewer_code(p)]:
            folder = path.rsplit("/", 1)[0]
            for spec in re.findall(r"from\s+[\"'](\.{1,2}/[^\"']+)[\"']", git.text(commit, path) or ""):
                target = os.path.normpath(os.path.join(folder, spec)).replace("\\", "/")
                hit = next((t for t in ts if t.rsplit(".", 1)[0] == target or t == target), None)
                mine = path in files
                if hit and not mine:
                    rows.append([path, "imports", hit])
                elif mine and not hit:
                    rows.append([path, "imports", target])
        out += rc.table(["file", "", "module"], sorted(rows)[:limit], "lll") if rows else ["(none found)"]
    return out


def pairs_lines(rules: Sequence[rc.Rule], files: Sequence[str], all_files: Sequence[str]) -> List[str]:
    out = ["# The \"must stay in step\" pairs these files take part in", ""]
    wanted = set(files)
    n = 0
    for rule in rules:
        for line, text in rule.bullets:
            named = rc.named_files(text, all_files)
            mine = [p for p in named if p in wanted]
            if mine:
                n += 1
                partners = ", ".join(p for p in named if p not in wanted) or "(in the bullet's words)"
                out += [f"- `.claude/rules/{rule.name}.md:{line}` names {', '.join(mine)}; partners: {partners}",
                        f"  {text}"]
    if not n:
        out.append("(no bullet of a rule names these files)")
    return out


def tests_lines(git: rc.Git, commit: str, unit: Optional[dict], files: Sequence[str],
                all_files: Sequence[str]) -> List[str]:
    out = ["# The tests that run this code", ""]
    named = [f"tests/test_{t}.py" for t in (unit or {}).get("tests", [])]
    mods = {rc.module_name(p) for p in files if p.endswith(".py")}
    importing = []
    for path in [p for p in all_files if p.startswith("tests/") and p.endswith(".py")]:
        text = git.text(commit, path) or ""
        if mods & rc.imports_of(text, path):
            importing.append(path)
    rows = []
    for path in sorted(set(named) | set(importing)):
        text = git.text(commit, path) or ""
        count = len(re.findall(r"^\s*(?:async )?def test", text, re.M))
        rows.append([path, count, "named by the map" if path in named else "", "imports the code"
                     if path in importing else ""])
    out += rc.table(["test file", "tests", "", ""], rows, "lrll") if rows else ["(none)"]
    return out


def packet(args) -> int:
    import review_units
    pid = rc.plain_id(args.id)
    private = rc.private_dir(args.private)
    git = rc.Git(args.repo)
    commit = git.resolve(args.commit or "HEAD")
    unit_map = rc.load_map(args.map or rc.default_map(git))
    all_files = git.files(commit)
    of, _ = rc.owners(unit_map, all_files)
    if pid.startswith("late-") and review_late_kind(pid, unit_map) == "area":
        areas = {u.get("area") for u in unit_map["units"]} | set(unit_map.get("outside") or {})
        if re.sub(r"-p\d+$", "", pid[len("late-"):]) not in areas:
            raise rc.Refused(f"refused: {pid} names no unit, sweep or area of the map")
    folder = os.path.join(private, "packets", pid)
    os.makedirs(folder, exist_ok=True)
    written = []
    write = lambda name, text: written.append(rc.write_text(folder, name, text))  # noqa: E731
    sweep_match = re.fullmatch(r"((?:SW|FL)\d+)p(\d+)", pid)
    late = pid.startswith("late-")
    unit, half, files, places, sweep, area = None, None, [], [], None, None
    outlines, notes, late_row = None, [], None
    if sweep_match:
        sweep = sweep_match.group(1)
        stored = _read_json(os.path.join(private, "places", f"{sweep}.json"))
        if stored and stored.get("commit") == commit:
            data, source = stored, f"{private}/places/{sweep}.json"
        else:
            catalogue = sweeps_catalogue(args.sweeps or default_sweeps(git))
            data, source = places_data(git, commit, unit_map, sweep, catalogue, args), "the tool's search"
        part = next((p for p in data["parts"] if p["id"] == pid), None)
        if part is None:
            raise rc.Refused(f"the sweep {sweep} has no part {pid} (it has {', '.join(p['id'] for p in data['parts'])})")
        places = part["places"]
        files = sorted({p["file"] for p in places})
        job = [f"# {pid}: part {sweep_match.group(2)} of the sweep {sweep}, {data['title']}", "",
               f"Commit: {commit}.", f"Places: {len(places)} (from {source}); the sweep: {data['places']} places in "
               f"{len(data['parts'])} parts.", f"Search: {data['search']}.",
               "The entry of docs/code-review/sweeps.md is your question; the places are in places.md.", "",
               "Files:"] + [f"- {p}" for p in files]
        write("places.md", "\n".join(places_markdown({**data, "parts": [part]})))
    elif late and review_late_kind(pid, unit_map) == "area":
        import review_changed
        files, job, places = review_changed.late_area_packet(git, commit, unit_map, pid, private, write, args)
        area, sweep = re.sub(r"-p\d+$", "", pid[len("late-"):]), pid
    elif late and review_late_kind(pid, unit_map) == "sweep":
        import review_changed
        files, job, places = review_changed.late_sweep_packet(git, commit, unit_map, pid, private, write, args)
        sweep = pid
    else:
        base = pid[len("late-"):] if late else pid
        ctx = review_units.Context(args)
        unit, half, files = review_units.resolve_unit(ctx, base)
        area = unit.get("area")
        outlines, notes = rc.outlines(git, commit, files)
        if late:  # the row of `changed --picked` that validate --late counts against: the half's, else the unit's
            import review_changed
            rows = review_changed._late_json(private).get("units", [])
            late_row = next((u for u in rows if u.get("id") == base), None) or \
                next((u for u in rows if u.get("id") == unit["id"]), None)
        job = [f"# {pid}: {'a read of late code of' if late else 'the read of'} {unit['id']}, {unit.get('name', '')}",
               "", f"Commit: {commit}.", f"Area: {area}; effort: {unit.get('effort')}; read: {unit.get('read')}.",
               f"Binds: {unit.get('binds', '')}", f"Rules: {', '.join(unit.get('rules', [])) or 'none'}; code map: "
               f"docs/code-map/{unit.get('code_map')}.", ""] + \
            job_files(git, commit, files, outlines, notes, half, late, late_row)
        if half:
            job += ["", f"Your half: {half['text']}", "The whole file's outline is in outline.md; the other half is "
                    "another agent's."]
        if late:
            import review_changed
            job += review_changed.late_unit_packet(git, commit, unit_map, unit, half, files, private, write, args)
    if outlines is None:
        outlines, notes = rc.outlines(git, commit, files)
    text = ["# Outline", ""] + [f"- note: {n}" for n in notes]
    for path in files:
        fns = outlines.get(path)
        if fns is None:
            text += [f"## {path}", "", "(not code the outline reads: read it whole)", ""]
        elif sweep:
            wanted = {p.get("function") for p in places if p["file"] == path}
            text += outline_lines(path, [f for f in fns if f.name in wanted or any(
                w and w.startswith(f.name + ".") for w in wanted)])
        else:  # the entries to count; for a read of late code only where it reads the unit whole
            text += outline_lines(path, fns, half, count=not rc.outline_unmade(path, notes) and (
                not late or bool(late_row and late_row.get("whole"))))
    write("job.md", "\n".join(job))
    write("outline.md", "\n".join(text))
    # a sweep's part and a run of late places (`late-<area>`, `late-<sweep>`: `sweep` set) carry in digest.md the
    # digest items that concern their places, in digest-more.md the other items of their areas, and only the leads
    # that concern their places (spec.md, section 5.2, items 36 and 40; the user, 2026-12-15: "Carry the rest to
    # search", "Same as a sweep part"); a unit, a half and a read of late code their area's two files as they are
    by_places = sweep is not None
    matched_only = bool(getattr(args, "digest_matched_only", False))
    unmade = {p for p in files if rc.outline_unmade(p, notes)}
    areas = sorted({area} if area else {rc.area_of(unit_map, of.get(p)) for p in files})
    digest: List[str] = []
    more: List[str] = []
    kept = given = sources = 0
    concerns = digest_matcher(places, all_files) if by_places else None
    if by_places:
        # the pointer to the second file only where a digest file of the areas exists (else none is written)
        split = any(os.path.exists(os.path.join(private, "digest", f"{a}{s}.md")) for a in areas for s in ("", "-more"))
        rest_note = "" if not split else " The other items of your areas are not in this packet." if matched_only \
            else " The other items of your areas are in digest-more.md: search it before you call something a fault."
        digest += ["# The digest's items that concern your places", "",
                   "Only the items that name a file of your places (its path, or a base name one tracked file has), "
                   "its module in a dotted name (`store.save`), or a function of a place (its qualified name; its "
                   "own name alone where that holds an underscore or a capital). Each item is known or decided, not "
                   "a finding: where one matches what you judge, give its id and keep it." + rest_note, ""]
        more += ["# The digest's other items of your areas: search them before you call something a fault", "",
                 "The items of your areas' digests that name none of your places' files, modules or functions (those "
                 "that do are in digest.md). Each is known or decided, not a finding: where one matches what you "
                 "judge, give its id and keep it.", ""]
    for a in areas:
        for suffix in ("", "-more"):
            path = os.path.join(private, "digest", f"{a}{suffix}.md")
            if not os.path.exists(path):
                if not suffix:
                    digest += [f"No digest for the area {a}: {path} does not exist.", ""]
                continue
            with open(path, encoding="utf-8") as f:
                text = f.read()
            if not by_places:  # the capped items, and the overflow as a second file to search (item 36)
                (more if suffix else digest).extend([f"<!-- {path} -->", text, ""])
                continue
            _, items = digest_items(text)
            hits, rest = [], []
            for item in items:
                (hits if concerns(item) else rest).append(item)
            kept, given, sources = kept + len(hits), given + len(items), sources + 1
            digest += [f"<!-- {path}: {len(hits)} of {len(items)} items -->"] + hits + [""]
            more += [f"<!-- {path}: {len(rest)} of {len(items)} items, naming none of your places -->"] + rest + [""]
    if by_places and (matched_only or not sources):  # the rest left out, for a check; or no digest file to split
        more = []
    elif by_places and kept == given:
        more.append("(none: every item of your areas' digests names one of your places)" if given else
                    "(none: your areas' digest files hold no item)")
    write("digest.md", "\n".join(digest))
    if more:
        write("digest-more.md", "\n".join(more))
    elif os.path.exists(os.path.join(folder, "digest-more.md")):  # an earlier packet's, made with other inputs
        os.remove(os.path.join(folder, "digest-more.md"))
    owners_of = sorted({of.get(p) for p in files if of.get(p) and not of[p].startswith("outside:")})
    all_leads = bool(getattr(args, "all_leads", False))
    spans = place_spans(places, outlines, sweep, unmade) if by_places else {}
    leads, lead_notes, seen = [], [], 0
    for uid in owners_of:
        rows = _read_json(os.path.join(private, "leads", f"{uid}.json"))
        if rows is None:
            lead_notes.append(f"no leads file {private}/leads/{uid}.json")
            continue
        for r in rows if isinstance(rows, list) else []:
            if r.get("file") not in files:
                continue
            if by_places:
                if not in_spans(spans, r["file"], r.get("line")):
                    continue
            elif half and r.get("line") and not half["start"] <= r["line"] <= half["end"]:
                continue
            seen += 1
            if all_leads or on_short_list(r):
                leads.append(r)
    short = "; ".join(f"{tool}: {', '.join(rules) if rules else 'all'}" for tool, rules in PACKET_LEADS.items())
    lead_summary = f"every lead (--all-leads): {len(leads)}" if all_leads else \
        f"the tools that stay in packets (spec.md, item 38; {short}): {len(leads)} of {seen} leads"
    lead_notes.append(lead_summary)
    if by_places:
        lead_notes.append(f"only the leads in the functions of the places (a place outside a function: within "
                          f"{MODULE_LEAD_LINES} lines of it; a whole file's place: the file)")
    written.append(rc.write_json(folder, "leads.json", {"notes": lead_notes, "leads": leads}))
    verdicts, vfolder = [], os.path.join(private, "verdicts")
    # in the catch-up: a sweep's verdict on code that changed since that sweep ran no longer holds (section 3.13)
    caught = (_read_json(os.path.join(private, "late", "changed.json")) or {}) if late else {}
    since_of = {b: {(f, re.sub(r"#\d+$", "", n)) for f, n in rows} for b, rows in
                caught.get("changed_since", {}).items()}
    if os.path.isdir(vfolder):
        for name in sorted(os.listdir(vfolder)):
            rows = _read_json(os.path.join(vfolder, name)) if name.endswith(".json") else None
            for r in rows if isinstance(rows, list) else []:
                # the commit the verdict's part ran at, else its sweep's oldest run, else the start
                ran = caught.get("part_base", {}).get(str(r.get("sweep", ""))) or caught.get("sweep_base", {}).get(
                    re.sub(r"p\d+$", "", str(r.get("sweep", ""))), caught.get("since"))
                if (r.get("file"), r.get("function") or "<module>") in since_of.get(ran, set()):
                    continue
                if r.get("file") in files and r.get("sweep") != sweep:
                    verdicts.append([r.get("sweep"), r.get("file"), r.get("function"), r.get("line"), r.get("verdict"),
                                     r.get("why", "")])
    write("verdicts.md", "\n".join(["# The sweeps' verdicts on places in these files", "",
                                    "Do not judge these places again.", ""] +
                                   (rc.table(["sweep", "file", "function", "line", "verdict", "why"], verdicts,
                                             "lllrll") if verdicts else
                                    [f"(none: {vfolder} holds no verdict for these files)"])))
    write("calls.md", "\n".join(calls_lines(git, commit, files, all_files, outlines)))
    write("tests.md", "\n".join(tests_lines(git, commit, unit, files, all_files)))
    write("pairs.md", "\n".join(pairs_lines(rc.rules_at(git, commit, all_files), files, all_files)))
    if not late:
        unused = _read_json(os.path.join(private, "unused", "unused.json"))
        if unused is None:
            cands = {"note": f"no candidates: {private}/unused/unused.json does not exist (unused --out)",
                     "candidates": []}
        else:
            rows = [c for uid in owners_of for c in unused.get("by_unit", {}).get(uid, []) if c.get("file") in files]
            cands = {"commit": unused.get("commit"), "candidates": rows}
        written.append(rc.write_json(folder, "candidates.json", cands))
    carried = "" if not by_places else " (no digest file of the areas)" if not sources else \
        f", the other {given - kept} left out (--digest-matched-only)" if matched_only else \
        f", the other {given - kept} in digest-more.md"
    print(f"packet {pid} at {commit[:10]}: {len(files)} files; leads: {lead_summary}"
          + (f"; digest items kept: {kept} of {given}{carried}" if by_places else ""))
    for path in written:
        print("written", path)
    return 0


def review_late_kind(pid: str, unit_map: dict) -> str:
    """A catch-up id: `late-<unit>` (a unit or a half), `late-<sweep>`, or `late-<area>[-p<k>]`."""
    rest = pid[len("late-"):]
    if re.fullmatch(r"(?:SW|FL)\d+", rest):
        return "sweep"
    ids = {u["id"] for u in unit_map["units"]}
    halves = {t.split(",", 1)[0].strip() for u in unit_map["units"] for t in u.get("parts") or []}
    if rest in ids or rest in halves:
        return "unit"
    return "area"


def add_parsers(add) -> None:
    p = add("places", "the places of a sweep, grouped into parts")
    p.add_argument("sweep", help="a sweep's id of sweeps.md (SW2, FL8, ...)")
    p.add_argument("--sweeps", help="the catalogue (default: docs/code-review/sweeps.md of the working tree)")
    p.add_argument("--parts", type=int, help="this many parts (default: the sweep's Runs in sweeps.md)")
    p.add_argument("--per-run", type=int, help="or this many places per part")
    p.add_argument("--chain", help="for SW3, FL1, FL5, FL6, FL9, FL11: the coordinator's chain (JSON or a table)")
    p.add_argument("--since", help="only the late places: the commit the sweep ran at (section 3.13)")
    p.add_argument("--picked", help="with --since: the picked commits, comma-separated")
    p.add_argument("--private", help="with --since: the private folder (its ledger and the places added by hand)")
    p.add_argument("--out", help="write <sweep>.json and <sweep>.md into this folder (outside the tracked tree)")
    p.set_defaults(run=cmd_places)
    k = add("packet", "the packet of a unit, a half, a sweep's part or a catch-up id")
    k.add_argument("id", help="S2, W1a, SW2p1, late-W2a, late-web, late-SW6, ...")
    k.add_argument("--private", required=True, help="the private folder: packets/<id>/ is written there")
    k.add_argument("--sweeps", help="the catalogue (default: docs/code-review/sweeps.md of the working tree)")
    k.add_argument("--parts", type=int, help="for a sweep's part: the parts of the sweep (default: its Runs)")
    k.add_argument("--per-run", type=int, help="for a sweep's part: places per part; for a run of late places "
                                               f"(late-<area>): late places per run (default {rc.LATE_PER_RUN}, as "
                                               "`changed`)")
    k.add_argument("--chain", help="for a chain sweep's part: the coordinator's chain")
    k.add_argument("--all-leads", action="store_true", help="every lead of the files in leads.json, not only those of "
                                                            "the tools that stay in packets (for a check)")
    k.add_argument("--digest-matched-only", action="store_true",
                   help="for a sweep's part or a run of late places: carry only the digest's items that name one of "
                        "its places, leave the others out (for a check; default: the others go into digest-more.md)")
    k.set_defaults(run=packet)
