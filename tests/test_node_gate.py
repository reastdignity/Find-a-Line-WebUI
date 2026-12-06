"""The source check that a test which reaches Node skips without it (the flaky-tests task, the user's D1 of
2026-12-06): two tests of test_store_share.py called test_viewer's `_run_node` and `_store_bundle` with no gate and
failed with `FileNotFoundError: 'node'` in a Linux container without Node instead of skipping. Every test function of
tests/ that reaches Node must have the Node skip, but the commented exceptions of NODE_REACHES_KEPT. Offline, no
Node, no browser.

Reaching Node: a process started with `node`, `npm` or `npx` (the first item of its argument list a literal, a
`which("node")` call or a name assigned from one in the same function; or a command string that starts with the
program), a call of `_run_node` or `_store_bundle` by name wherever it was imported from, or a call of a function or
class of tests/ or tools/ that reaches Node without its own skip, followed through every depth (by module and name,
through `import m`, `import m as a`, `from m import f as g`, function-local imports too); a class reaches Node when
one of its methods does. A fixture the test takes (a parameter named as a fixture of the test's module, imported into
it, or of tests/conftest.py, and the module's and conftest's autouse fixtures) is followed the same way, its own
fixtures too. Not followed: calls through an object (`self.f()`, `page.f()`), functions passed as values, a child
Python process (`findaline.py`, a tool started by its path), the code of the app.

The Node skip ("a condition that tests Node": node on PATH, a `which("node")` call, or a call of a function whose body
has one: `_node_ready`, `_browser_ready`; a path with "node_modules" in it alone is none, nor a `which` of npm or npx:
the user's strict rule of 2026-12-06, node itself must be there): a `pytest.mark.skipif` with such a
condition as the module's `pytestmark` (or in its list) or as a decorator of the test, written there or as a name
bound to it at module level (`node = pytest.mark.skipif(...)`, also imported from another module); or a
`pytest.skip` inside an `if` with such a condition, reached before the first line that reaches Node, in the test or
in a helper the test calls first (`_needs_node()`); or a fixture the test takes that skips so (it covers the test's
body; a fixture that reaches Node needs its own skip or the test's mark). A helper or fixture that skips so before
it reaches Node is no reach at all. A test module's `pytestmark` counts for its own tests only: a helper imported from
a module with the mark does not bring the mark along (the bug of test_store_share)."""

import ast
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
TESTS, TOOLS = REPO / "tests", REPO / "tools"

NODE_PROGRAMS = ("node", "npm", "npx")
NODE_HELPERS = ("_run_node", "_store_bundle")  # tests/test_viewer.py's: a reach by their name alone
PROCESS_CALLS = ("run", "Popen", "call", "check_call", "check_output", "create_subprocess_exec")

# Tests the check names that do not reach Node, in a way it cannot see: (file, test) -> why
NODE_REACHES_KEPT = {
    ("tests/test_lan_app.py", "test_never_the_apps_port"):
        "lan_app.main(['serve', ..., '--port', '8765']): serve refuses the app's port (SystemExit) before "
        "build_viewer, the tool's Node build; the check follows main into every command",
    ("tests/test_lan_app.py", "test_serve_needs_a_prepared_folder"):
        "lan_app.main(['serve', ...]) on a folder without the MARKER: serve refuses it before build_viewer",
    ("tests/test_lan_app.py", "test_prepare_copies_the_listed_runs_only"):
        "lan_app.main without --data-dir: argparse's SystemExit before any command; `prepare` builds nothing",
}


def _names(node, skip_nested: bool = False):
    """The nodes under `node`; with skip_nested, not those inside a function, class or lambda under it."""
    for child in ast.iter_child_nodes(node):
        yield child
        if not (skip_nested and isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda))):
            yield from _names(child, skip_nested)


def _imports(nodes) -> dict:
    """{local name: (module, name)} of `from module import name [as local]`, {local: (module, None)} of `import
    module [as local]` (a dotted import binds its first part's name to that part)."""
    found = {}
    for n in nodes:
        if isinstance(n, ast.ImportFrom) and n.module and not n.level:
            for a in n.names:
                found[a.asname or a.name] = (n.module, a.name)
        elif isinstance(n, ast.Import):
            for a in n.names:
                found[a.asname or a.name.split(".")[0]] = (a.name if a.asname else a.name.split(".")[0], None)
    return found


def _callee(call) -> str:
    """The name a call calls (`run`, `which`, `_run_node`), "" for anything else."""
    return getattr(call.func, "attr", getattr(call.func, "id", ""))


def _is_fixture(node) -> bool:
    return any(_callee(d) == "fixture" if isinstance(d, ast.Call) else getattr(d, "attr", getattr(d, "id", "")) == "fixture"
               for d in getattr(node, "decorator_list", []))


def _autouse(node) -> bool:
    return any(isinstance(d, ast.Call) and _callee(d) == "fixture"
               and any(k.arg == "autouse" and getattr(k.value, "value", False) is True for k in d.keywords)
               for d in node.decorator_list)


def _which_node(node, programs=NODE_PROGRAMS) -> bool:
    """`which("node")` (shutil.which, __import__("shutil").which, ...) of a Node program (of `programs`)."""
    return (isinstance(node, ast.Call) and _callee(node) == "which" and bool(node.args)
            and isinstance(node.args[0], ast.Constant) and node.args[0].value in programs)


def _skip_call(node) -> bool:
    """`pytest.skip(...)` or a bare `skip(...)`."""
    return (isinstance(node, ast.Call) and _callee(node) == "skip"
            and (isinstance(node.func, ast.Name) or getattr(node.func.value, "id", "") == "pytest"))


class Sources:
    """The modules of tests/ and tools/ by their import name (both folders are on the tests' sys.path), with what
    the check needs of each: its top-level functions and classes, its module-level imports and markers."""

    def __init__(self, modules: dict):
        self.files = {name: file for name, (file, _) in modules.items()}
        self.trees = {name: tree for name, (_, tree) in modules.items()}
        self.defs = {name: {n.name: n for n in tree.body
                            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
                     for name, tree in self.trees.items()}
        self.imports = {name: _imports(_names(tree, skip_nested=True)) for name, tree in self.trees.items()}
        self.marks = {}  # module -> {name: the value bound to it at module level}
        for name, tree in self.trees.items():
            self.marks[name] = {t.id: n.value for n in tree.body if isinstance(n, ast.Assign) for t in n.targets
                                if isinstance(t, ast.Name)}
        self._reach, self._mentions, self._gate, self._under, self._local = {}, {}, {}, {}, {}

    def under(self, node) -> list:
        """The nodes under `node` (nested functions and lambdas too), kept."""
        if id(node) not in self._under:
            self._under[id(node)] = list(ast.walk(node))[1:]
        return self._under[id(node)]

    def local(self, node) -> dict:
        """A function's own imports (`_imports` of its body), kept; {} for an expression."""
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return {}
        if id(node) not in self._local:
            self._local[id(node)] = _imports(self.under(node))
        return self._local[id(node)]

    # -- names ------------------------------------------------------------------------------------------------------

    def definition(self, module: str, name: str, depth: int = 0):
        """(module, node) of the function or class `name` means in `module`, through re-imports; None outside."""
        if module not in self.trees or depth > 8:
            return None
        if name in self.defs[module]:
            return module, self.defs[module][name]
        found = self.imports[module].get(name)
        if found and found[1]:
            return self.definition(found[0], found[1], depth + 1)
        return None

    def value(self, module: str, name: str, depth: int = 0):
        """(module, expression) bound to `name` at module level in `module`, through re-imports; None outside."""
        if module not in self.trees or depth > 8:
            return None
        if name in self.marks[module]:
            return module, self.marks[module][name]
        found = self.imports[module].get(name)
        if found and found[1]:
            return self.value(found[0], found[1], depth + 1)
        return None

    def target(self, module: str, local: dict, expr):
        """(module, name) an expression names (a call's function, a decorator): a name of the scope's local imports,
        the module's own or its imports, or `m.name` of an imported module; None for anything else."""
        if isinstance(expr, ast.Name):
            if expr.id in local:
                return local[expr.id] if local[expr.id][1] else None
            if expr.id in self.defs[module] or expr.id in self.marks[module]:
                return module, expr.id
            found = self.imports[module].get(expr.id)
            return found if found and found[1] else None
        if isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name):
            found = local.get(expr.value.id) or self.imports[module].get(expr.value.id)
            if found and found[1] is None:
                return found[0], expr.attr
        return None

    def called(self, module: str, local: dict, call):
        """(module, node) of the function or class a call calls, None outside tests/ and tools/."""
        named = self.target(module, local, call.func)
        return self.definition(*named) if named else None

    # -- conditions -------------------------------------------------------------------------------------------------

    def mentions_node(self, module: str, node, depth: int = 0) -> bool:
        """A function's body (or an expression) asks for node on PATH (`which("node")`), itself, in a function it
        calls (a predicate: `_node_ready`, `_browser_ready`) or in a name's module-level value (`HAS_NODE =
        shutil.which("node") is not None`); a "node_modules" path or a `which` of npm or npx alone is none."""
        key = (module, id(node))
        if key in self._mentions:
            return self._mentions[key]
        self._mentions[key] = False
        local = self.local(node)
        found = False
        for n in [node, *self.under(node)]:
            if _which_node(n, ("node",)):
                found = True
                break
            if isinstance(n, ast.Call) and depth < 4:
                called = self.called(module, local, n)
                if called and self.mentions_node(*called, depth=depth + 1):
                    found = True
                    break
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and depth < 4 and n.id not in local:
                bound = self.value(module, n.id)
                if bound and self.mentions_node(*bound, depth=depth + 1):
                    found = True
                    break
        self._mentions[key] = found
        return found

    def node_mark(self, module: str, expr, depth: int = 0) -> bool:
        """A marker that skips without Node: `pytest.mark.skipif(<a condition that tests Node>, ...)`, or a name of
        one bound at module level (here or in the module it was imported from)."""
        if isinstance(expr, ast.Call) and _callee(expr) == "skipif":
            conditions = expr.args[:1] + [k.value for k in expr.keywords if k.arg == "condition"]
            return any(self.mentions_node(module, c) for c in conditions)
        if depth < 8 and isinstance(expr, (ast.Name, ast.Attribute)):
            named = self.target(module, {}, expr)
            bound = self.value(*named) if named else None
            return bool(bound) and self.node_mark(*bound, depth=depth + 1)
        return False

    def module_gated(self, module: str) -> bool:
        """The module's `pytestmark` (its own, or the name imported into it: `from test_viewer import pytestmark`, which
        pytest reads as the module's) holds a Node skip."""
        bound = self.value(module, "pytestmark")
        if bound is None:
            return False
        where, mark = bound
        marks = mark.elts if isinstance(mark, (ast.List, ast.Tuple)) else [mark]
        return any(self.node_mark(where, m) for m in marks)

    # -- reaches and gates ------------------------------------------------------------------------------------------

    def _process(self, call, which_names: set) -> bool:
        """A process started with a Node program: subprocess's run/Popen/call/check_call/check_output or asyncio's
        create_subprocess_exec, its first argument a list or tuple whose first item is the program (a literal, a
        `which` of it, a name assigned from one), or a command string starting with it."""
        if not (isinstance(call, ast.Call) and _callee(call) in PROCESS_CALLS
                and (isinstance(call.func, ast.Name) or isinstance(call.func.value, ast.Name))):
            return False
        argv = (call.args[:1] or [k.value for k in call.keywords if k.arg == "args"])[:1]
        if not argv:
            return False
        first = argv[0].elts[0] if isinstance(argv[0], (ast.List, ast.Tuple)) and argv[0].elts else argv[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            word = first.value.strip().split(" ")[0] if first is argv[0] else first.value
            return word.lower().removesuffix(".exe").removesuffix(".cmd") in NODE_PROGRAMS
        return _which_node(first) or (isinstance(first, ast.Name) and first.id in which_names)

    def reaches(self, module: str, node) -> list:
        """(line, what) of each place in a function's body (its nested functions and lambdas too) that reaches Node
        without a skip of its own: a Node process, a call of a NODE_HELPERS name, a call of a function or class that
        reaches Node (`reaches_ungated`)."""
        local, nodes = self.local(node), self.under(node)
        which_names = {t.id for n in nodes if isinstance(n, ast.Assign) and _which_node(n.value)
                       for t in n.targets if isinstance(t, ast.Name)}
        found = []
        for n in nodes:
            if not isinstance(n, ast.Call):
                continue
            named = self.target(module, local, n.func)
            if self._process(n, which_names):
                found.append((n.lineno, "a Node process"))
            elif _callee(n) in NODE_HELPERS or (named and named[1] in NODE_HELPERS):
                found.append((n.lineno, named[1] if named and named[1] in NODE_HELPERS else _callee(n)))
            else:
                called = self.definition(*named) if named else None
                if called and self.reaches_ungated(*called):
                    found.append((n.lineno, f"{_callee(n)} ({self.files[called[0]]})"))
        return found

    def gate_line(self, module: str, node) -> float:
        """The first line of a function that skips without Node: an `if` with a condition that tests Node and a
        `pytest.skip` inside, or a call of a function that skips so (`skips`); inf without one."""
        key = (module, id(node))
        if key in self._gate:
            return self._gate[key]
        self._gate[key] = float("inf")  # a function that calls itself: no gate through the cycle
        local = self.local(node)
        lines = []
        for n in self.under(node):
            if isinstance(n, ast.If) and self.mentions_node(module, n.test) \
                    and any(_skip_call(x) for b in n.body for x in [b, *self.under(b)]):
                lines.append(n.lineno)
            elif isinstance(n, ast.Call):
                called = self.called(module, local, n)
                if called and isinstance(called[1], (ast.FunctionDef, ast.AsyncFunctionDef)) and self.skips(*called):
                    lines.append(n.lineno)
        self._gate[key] = min(lines, default=float("inf"))
        return self._gate[key]

    def fixtures(self, module: str, node, test_module: str) -> list:
        """(module, node) of the fixtures a function takes by its parameters, as pytest finds them: named in the
        test's module (its own or imported there), else in tests/conftest.py, never in the fixture's own module
        (a fixture of shared.py sees only what the test sees) and, for a test, the autouse fixtures of its module
        and of conftest."""
        names = [a.arg for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs]
        found = []
        for name in names:
            for where in (test_module, "conftest"):  # pytest's order (the code review's R1)
                d = self.definition(where, name)
                if d and _is_fixture(d[1]):
                    found.append(d)
                    break
        if node.name.startswith("test"):
            for where in (test_module, "conftest"):
                found += [(where, d) for d in self.defs.get(where, {}).values() if _is_fixture(d) and _autouse(d)]
        return found

    def reaches_ungated(self, module: str, node, test_module: str | None = None) -> bool:
        """A function, fixture or class reaches Node before any skip of its own (a class: one of its methods does;
        a fixture: its body or a fixture it takes)."""
        key = (module, id(node))
        if key in self._reach:
            return self._reach[key]
        self._reach[key] = False  # a cycle reaches nothing new
        if isinstance(node, ast.ClassDef):
            found = any(self.reaches_ungated(module, m) for m in node.body
                        if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)))
        else:
            gate = self.gate_line(module, node)
            setup = node.lineno if _is_fixture(node) and any(  # a fixture's fixtures: named for the same test
                self.reaches_ungated(*f, test_module=test_module or module)
                for f in self.fixtures(module, node, test_module or module)) else None
            found = setup is not None or any(line < gate for line, _ in self.reaches(module, node))
        self._reach[key] = found
        return found

    def skips(self, module: str, node) -> bool:
        """A function or fixture skips without Node before it reaches Node (or reaches nothing): `_needs_node()`,
        test_words' `node()`, test_view_default's `bundles`."""
        return self.gate_line(module, node) < float("inf") and not self.reaches_ungated(module, node)

    def findings(self, test_modules) -> list:
        """(file, line, test, what) of each test function of `test_modules` that reaches Node (in its body or in a
        fixture it takes) without the Node skip."""
        found = []
        for module in test_modules:
            if self.module_gated(module):
                continue
            for test in self.defs[module].values():
                if not isinstance(test, (ast.FunctionDef, ast.AsyncFunctionDef)) or not test.name.startswith("test") \
                        or _is_fixture(test) or any(self.node_mark(module, d) for d in test.decorator_list):
                    continue
                fixtures = self.fixtures(module, test, module)
                gate = 0 if any(self.skips(*f) for f in fixtures) else self.gate_line(module, test)
                ungated = [(-1, f"the fixture {f[1].name} ({self.files[f[0]]})") for f in fixtures
                           if self.reaches_ungated(*f, test_module=module)]
                ungated += [(line, what) for line, what in self.reaches(module, test) if line < gate]
                if ungated:
                    line, what = min(ungated)
                    found.append((self.files[module], test.lineno, test.name,
                                  what if line < 0 else f"line {line}: {what}"))
        return found


def sources_of(files: dict) -> Sources:
    """Sources of {file name as shown: text}: each module named by its file's stem."""
    return Sources({Path(file).stem: (file, ast.parse(text)) for file, text in files.items()})


def _real():
    """tests/ and tools/ as the tests import them (their top-level files), and the test modules of tests/."""
    files = {}
    for folder in (TOOLS, TESTS):  # tests/ last: a name in both is the test folder's (none today)
        for path in sorted(folder.glob("*.py")):
            files[path.relative_to(REPO).as_posix()] = path.read_text(encoding="utf-8")
    sources = sources_of(files)
    return sources, sorted(name for name, file in sources.files.items()
                           if file.startswith("tests/") and name.startswith("test_"))


def _sample(*lines):
    return "\n".join(lines) + "\n"


NODE_COND = 'shutil.which("node") is None or not os.path.isdir(os.path.join(VIEWER, "node_modules", "esbuild"))'
GATE = f'@pytest.mark.skipif({NODE_COND}, reason="needs Node")'
HEAD = "import os, shutil, subprocess, pytest"

# {sample: ({file: text}, the tests the check names)}: every test module of a sample is checked
SAMPLES = {
    "processes": ({"test_a.py": _sample(
        HEAD, "import asyncio",
        "def test_literal(tmp_path):", "    subprocess.run(['node', '-e', 'x'], check=True)",
        "def test_npm():", "    subprocess.check_call(['npm', 'ci'], cwd='viewer')",
        "def test_npx_tuple():", "    subprocess.Popen(('npx', 'tsc'))",
        "def test_keyword():", "    subprocess.run(args=['node.exe', 'x.js'])",
        "def test_cmd_suffix():", "    subprocess.run(['npm.cmd', 'ci'], cwd='viewer')",
        "def test_which():", "    subprocess.run([shutil.which('node'), 'x.js'])",
        "def test_name_of_which():", "    node = shutil.which('node')", "    subprocess.run([node, 'build.mjs'])",
        "def test_command_string():", "    subprocess.run('npm run build', shell=True)",
        "async def test_async():", "    await asyncio.create_subprocess_exec('node', 'x.js')",
        "def test_in_a_lambda():", "    go = lambda: subprocess.check_output(['node', 'x.js'])", "    go()",
        "def test_not_processes():", "    assert tl.command_kind(['npm', 'run', 'build']) == 'npm'",
        "    assert 'node' in text and shutil.which('node')", "    subprocess.run(['python', 'node.py'])",
        "    subprocess.run([EDGE, '--headless'])", "    page.evaluate('run([\"node\"])')")},
        {"test_literal", "test_npm", "test_npx_tuple", "test_keyword", "test_cmd_suffix", "test_which",
         "test_name_of_which", "test_command_string", "test_async", "test_in_a_lambda"}),
    "helpers by name": ({"test_a.py": _sample(
        HEAD, "from test_viewer import _run_node, _store_bundle", "import test_viewer",
        "def test_run_node(tmp_path):", "    _run_node(tmp_path, bundle, 'script')",
        "def test_store_bundle_attribute(tmp_path):", "    test_viewer._store_bundle(tmp_path)",
        "def test_local_import(tmp_path):", "    from test_viewer import _store_bundle as bundle_of",
        "    bundle_of(tmp_path)")},
        {"test_run_node", "test_store_bundle_attribute", "test_local_import"}),
    "helpers followed": ({
        "test_a.py": _sample(
            HEAD, "import tool as t", "from tool import build, Page", "from test_b import chain",
            "def test_imported_helper(tmp_path):", "    build(tmp_path)",
            "def test_module_alias(tmp_path):", "    t.build(tmp_path)",
            "def test_function_local_import(tmp_path):", "    from tool import build as b", "    b(tmp_path)",
            "def test_class(tmp_path):", "    with Page() as page:", "        page.goto('/')",
            "def test_two_modules_deep(tmp_path):", "    chain(tmp_path)",
            "def test_quiet_helpers(tmp_path):", "    t.quiet(tmp_path)", "    Page.name"),
        "test_b.py": _sample("from tool import build", "def chain(path):", "    return build(path)"),
        "tool.py": _sample(
            "import subprocess", "def build(out):", "    subprocess.run(['node', 'build.mjs', '--out', out])",
            "def quiet(out):", "    return out",
            "class Page:", "    def __enter__(self):", "        node = shutil.which('node')",
            "        subprocess.run([node, 'build.mjs'])", "        return self")},
        {"test_imported_helper", "test_module_alias", "test_function_local_import", "test_class",
         "test_two_modules_deep"}),
    "fixtures followed": ({
        "test_a.py": _sample(
            HEAD, "from test_b import built_elsewhere",
            "@pytest.fixture", "def built(tmp_path):", "    subprocess.run(['node', 'build.mjs'])",
            "@pytest.fixture(scope='module')", "def over(built):", "    return built",
            "def test_fixture(built):", "    assert built",
            "def test_fixture_of_a_fixture(over):", "    assert over",
            "def test_imported_fixture(built_elsewhere):", "    assert built_elsewhere",
            "def test_conftest_fixture(from_conftest):", "    assert from_conftest",
            "def test_fixture_before_the_skip(built):",
            f"    if {NODE_COND}:", "        pytest.skip('needs Node')"),
        "test_b.py": _sample(HEAD, "@pytest.fixture", "def built_elsewhere():", "    subprocess.run(['npx', 'x'])"),
        "test_c.py": _sample(HEAD, "def test_autouse():", "    assert True"),
        "conftest.py": _sample(HEAD, "@pytest.fixture", "def from_conftest():", "    subprocess.run(['node', 'x.js'])")},
        {"test_fixture", "test_fixture_of_a_fixture", "test_imported_fixture", "test_conftest_fixture",
         "test_fixture_before_the_skip"}),
    "autouse": ({
        "test_a.py": _sample(
            HEAD, "@pytest.fixture(autouse=True)", "def build_first():", "    subprocess.run(['node', 'build.mjs'])",
            "def test_any():", "    assert True")},
        {"test_any"}),
    "autouse in conftest": ({
        "test_a.py": _sample(HEAD, "def test_any_module():", "    assert True"),
        "conftest.py": _sample(HEAD, "@pytest.fixture(autouse=True)", "def build_for_all():",
                               "    subprocess.run(['node', 'build.mjs'])")},
        {"test_any_module"}),
    # A fixture's own fixtures are named as pytest names them: in the test's module (its own or imported there), else
    # in conftest, never in the fixture's own module (the code review's R1, run for real: shared.py's `deep` unused,
    # conftest's taken; without conftest's, "fixture 'deep' not found"), at every depth
    "fixture lookup order": ({
        "test_a.py": _sample(
            HEAD, "from shared import outer, outer_too, outer_three, two_deep, middle",
            "@pytest.fixture", "def inner():", "    subprocess.run(['node', 'build.mjs'])",
            "def test_override_in_the_test_module(outer):", "    assert outer",
            "def test_conftest_not_the_fixtures_module(outer_too):", "    assert outer_too",
            "def test_conftest_that_reaches(outer_three):", "    assert outer_three",
            "def test_override_two_fixtures_deep(two_deep):", "    assert two_deep"),
        "shared.py": _sample(
            HEAD, "@pytest.fixture", "def outer(inner):", "    return inner",
            "@pytest.fixture", "def inner():", "    return 'no Node here'",
            "@pytest.fixture", "def outer_too(deep):", "    return deep",
            "@pytest.fixture", "def deep():", "    subprocess.run(['npx', 'x'])",
            "@pytest.fixture", "def outer_three(deeper):", "    return deeper",
            "@pytest.fixture", "def deeper():", "    return 'no Node here'",
            "@pytest.fixture", "def two_deep(middle):", "    return middle",
            "@pytest.fixture", "def middle(inner):", "    return inner"),
        "conftest.py": _sample(HEAD, "@pytest.fixture", "def deep():", "    return 'no Node here'",
                               "@pytest.fixture", "def deeper():", "    subprocess.run(['node', 'x.js'])")},
        {"test_override_in_the_test_module", "test_conftest_that_reaches", "test_override_two_fixtures_deep"}),
    "module marks": ({
        "test_mark.py": _sample(HEAD, f"pytestmark = pytest.mark.skipif({NODE_COND}, reason='needs Node')",
                                "def test_gated():", "    subprocess.run(['node', 'x.js'])"),
        "test_list.py": _sample(HEAD, "pytestmark = [pytest.mark.slow,",
                                "              pytest.mark.skipif(shutil.which('node') is None, reason='needs Node')]",
                                "def test_gated():", "    subprocess.run(['node', 'x.js'])"),
        "test_imported_mark.py": _sample(HEAD, "from test_viewer import pytestmark, run_ts  # the skip without Node",
                                         "def test_gated(tmp_path):", "    run_ts(tmp_path, 'm', 's')"),
        "test_viewer.py": _sample(HEAD, f"pytestmark = pytest.mark.skipif({NODE_COND}, reason='needs Node')",
                                  "def run_ts(tmp_path, module, script):", "    subprocess.run(['node', 'x.js'])",
                                  "def _run_node(tmp_path, bundle, script):", "    subprocess.run(['node', 'x.js'])"),
        "test_mark_stays_home.py": _sample(HEAD, "from test_viewer import _run_node, run_ts",
                                           "def test_helper_without_its_modules_mark(tmp_path):",
                                           "    _run_node(tmp_path, None, '')",
                                           "def test_run_ts_without_its_modules_mark(tmp_path):",
                                           "    run_ts(tmp_path, 'm', 's')"),
        "test_other_mark.py": _sample(HEAD, "pytestmark = pytest.mark.skipif(not os.path.exists(EDGE), reason='Edge')",
                                      "def test_edge_module():", "    subprocess.run(['node', 'x.js'])"),
        "test_folder_mark.py": _sample(HEAD, "pytestmark = pytest.mark.skipif(",
                                       "    not os.path.isdir(os.path.join(VIEWER, 'node_modules')), reason='npm ci')",
                                       "def test_folder_module():", "    subprocess.run(['node', 'x.js'])")},
        {"test_helper_without_its_modules_mark", "test_run_ts_without_its_modules_mark", "test_edge_module",
         "test_folder_module"}),
    "decorators": ({
        "test_a.py": _sample(
            HEAD, "from test_b import needs_node",
            "node = pytest.mark.skipif(shutil.which('node') is None, reason='needs Node')",
            "esbuild = pytest.mark.skipif(not os.path.isdir(os.path.join(VIEWER, 'node_modules', 'esbuild')),",
            "                             reason='needs npm ci')",
            "edge = pytest.mark.skipif(not os.path.exists(EDGE), reason='needs Edge')",
            "def _node_ready():", "    return shutil.which('node') is not None",
            "HAS_NODE = shutil.which('node') is not None",
            GATE, "def test_inline():", "    subprocess.run(['node', 'x.js'])",
            "@pytest.mark.skipif(not HAS_NODE, reason='needs Node')", "def test_module_value():",
            "    subprocess.run(['node', 'x.js'])",
            "@node", "def test_named_marker():", "    subprocess.run(['node', 'x.js'])",
            "@needs_node", "def test_imported_marker():", "    subprocess.run(['node', 'x.js'])",
            "@esbuild", "def test_node_modules_condition():", "    subprocess.run(['node', 'x.js'])",
            "@pytest.mark.skipif(not _node_ready(), reason='needs Node')", "def test_predicate():",
            "    subprocess.run(['node', 'x.js'])",
            "@pytest.mark.skipif(condition=not _node_ready(), reason='needs Node')", "def test_condition_keyword():",
            "    subprocess.run(['node', 'x.js'])",
            "@pytest.mark.parametrize('k', [1, 2])", "@edge", "def test_edge_only(k):", "    subprocess.run(['node', 'x.js'])",
            "@pytest.mark.skipif(sys.platform == 'win32', reason='not on Windows')", "def test_other_condition():",
            "    subprocess.run(['node', 'x.js'])",
            "@pytest.mark.skipif(not os.path.exists(EDGE) or not _playwright(), reason='Edge, Playwright')",
            "def test_browser_only():", "    subprocess.run(['node', 'x.js'])",
            "@pytest.mark.skipif(shutil.which('npm') is None, reason='needs npm')", "def test_npm_on_path_only():",
            "    subprocess.run(['node', 'x.js'])"),
        "test_b.py": _sample(HEAD, "needs_node = pytest.mark.skipif(shutil.which('node') is None, reason='needs Node')")},
        # strict (the user's rule of 2026-12-06): node on PATH, with node_modules or alone; the folder alone is none
        {"test_node_modules_condition", "test_edge_only", "test_other_condition", "test_browser_only",
         "test_npm_on_path_only"}),
    "skips in the body": ({
        "test_a.py": _sample(
            HEAD, "def _needs_node():", f"    if {NODE_COND}:", "        pytest.skip('needs Node')",
            "def _node_ready():", "    return shutil.which('node') is not None",
            "def node(tmp_path, entry):", "    if not shutil.which('node'):", "        pytest.skip('needs Node')",
            "    subprocess.run(['node', '-e', entry])",
            "def late(tmp_path):", "    subprocess.run(['node', 'x.js'])", "    _needs_node()",
            "def test_skip_first(tmp_path):", f"    if {NODE_COND}:", "        pytest.skip('needs Node')",
            "    subprocess.run(['node', 'x.js'])",
            "def test_skip_by_predicate(tmp_path):", "    from test_viewer import run_ts",
            "    if not _node_ready():", "        pytest.skip('needs Node')", "    run_ts(tmp_path, 'm', 's')",
            "def test_skip_helper_first(tmp_path):", "    _needs_node()", "    subprocess.run(['node', 'x.js'])",
            "def test_helper_that_skips_itself(tmp_path):", "    node(tmp_path, 'src/a.ts')",
            "def test_skip_too_late(tmp_path):", "    subprocess.run(['node', 'x.js'])",
            f"    if {NODE_COND}:", "        pytest.skip('needs Node')",
            "def test_skip_helper_too_late(tmp_path):", "    subprocess.run(['node', 'x.js'])", "    _needs_node()",
            "def test_helper_that_skips_late(tmp_path):", "    late(tmp_path)",
            "def test_skip_of_another_kind(tmp_path):", "    if not os.path.exists(EDGE):", "        pytest.skip('Edge')",
            "    subprocess.run(['node', 'x.js'])",
            "def test_no_skip_under_the_condition(tmp_path):", "    if shutil.which('node') is None:",
            "        print('no Node')", "    subprocess.run(['node', 'x.js'])",
            "def test_folder_only_skip(tmp_path):",
            "    if not os.path.isdir(os.path.join(VIEWER, 'node_modules', 'esbuild')):",
            "        pytest.skip('npm ci')", "    subprocess.run(['node', 'x.js'])"),
        "test_viewer.py": _sample(HEAD, "def run_ts(tmp_path, module, script):", "    subprocess.run(['node', 'x.js'])")},
        {"test_skip_too_late", "test_skip_helper_too_late", "test_helper_that_skips_late", "test_skip_of_another_kind",
         "test_no_skip_under_the_condition", "test_folder_only_skip"}),
    # The check reads lines: a reach on the skip's own line (in its condition, after it) counts as after the skip
    "a reach on the gate's line": ({
        "test_a.py": _sample(
            HEAD, "def _needs_node():", f"    if {NODE_COND}:", "        pytest.skip('needs Node')",
            "def checked(tmp_path):",
            "    if shutil.which('node') is None or subprocess.run(['node', '-v']).returncode: pytest.skip('no Node')",
            "    subprocess.run(['node', 'x.js'])",
            "def test_reach_in_the_condition(tmp_path):",
            "    if shutil.which('node') is None or subprocess.run(['node', '-v']).returncode: pytest.skip('no Node')",
            "    subprocess.run(['node', 'x.js'])",
            "def test_skip_then_reach_on_one_line(tmp_path):", "    _needs_node(); subprocess.run(['node', 'x.js'])",
            "def test_helper_with_its_reach_in_the_condition(tmp_path):", "    checked(tmp_path)")},
        set()),
    "fixtures that skip": ({
        "test_a.py": _sample(
            HEAD, "@pytest.fixture(scope='module')", "def bundles(tmp_path_factory):", f"    if {NODE_COND}:",
            "        pytest.skip('needs Node')", "    subprocess.run(['node', '-e', 'build'])",
            "@pytest.fixture(scope='module')", "def folder_only(tmp_path_factory):",
            "    if not os.path.isdir(os.path.join(VIEWER, 'node_modules', 'esbuild')):",
            "        pytest.skip('esbuild missing')", "    subprocess.run(['node', '-e', 'build'])",
            "@pytest.fixture", "def built():", "    subprocess.run(['node', 'build.mjs'])",
            "def test_fixture_skips_first(bundles):", "    assert bundles",
            "def test_fixture_covers_the_body(bundles, tmp_path):", "    subprocess.run(['node', 'x.js'])",
            "def test_another_fixture_reaches(bundles, built):", "    assert built",
            "def test_fixture_skips_on_the_folder_only(folder_only):", "    assert folder_only")},
        {"test_another_fixture_reaches", "test_fixture_skips_on_the_folder_only"}),
    "cycles and plain tests": ({
        "test_a.py": _sample(
            HEAD, "def walk(n):", "    return walk(n - 1) if n else 0",
            "def test_recursive_helper():", "    assert walk(3) == 0",
            "def test_plain(tmp_path):", "    assert (tmp_path / 'x').exists() is False",
            "def helper_test_like():", "    subprocess.run(['node', 'x.js'])")},
        set()),
}


@pytest.mark.parametrize("sample", sorted(SAMPLES))
def test_the_source_check_on_samples(sample):
    """The check names a test that reaches Node (a node, npm or npx process in every written form, `_run_node` or
    `_store_bundle` by name, a helper, class or fixture of another module, an autouse fixture of the module or of
    conftest, a fixture's fixture named in the test's module before its own and conftest, a module's `pytestmark`
    not carried by its imported helper) without the Node skip (an Edge or other skip is none, nor one that looks at a
    node_modules folder or npm only, a skip after the reach or a fixture that reaches before a body's skip), and no
    test that has it (node on PATH, with the folder or alone: the module's own or imported `pytestmark`, a decorator
    written out, a marker name of the module or imported, a predicate or module value, a `pytest.skip` or a skipping
    helper before the reach or on its line, a helper or fixture that skips before its own reach) or reaches nothing
    (no process of a Node program, a string, a call of another tool)."""
    files, flagged = SAMPLES[sample]
    sources = sources_of(files)
    tests = [name for name in sources.files if name.startswith("test_")]
    assert {test for _, _, test, _ in sources.findings(tests)} == flagged


def test_a_finding_names_the_place():
    """A finding gives the test's file, its line, its name and the first place that reaches Node (a fixture first)."""
    sources = sources_of({"tests/test_a.py": _sample(
        HEAD, "from test_viewer import _run_node", "@pytest.fixture", "def built():", "    subprocess.run(['node'])",
        "def test_body(tmp_path):", "    x = 1", "    _run_node(tmp_path, None, '')",
        "def test_fixture(built):", "    subprocess.run(['npm', 'ci'])")})
    assert sources.findings(["test_a"]) == [
        ("tests/test_a.py", 6, "test_body", "line 8: _run_node"),
        ("tests/test_a.py", 9, "test_fixture", "the fixture built (tests/test_a.py)")]


def test_every_test_that_reaches_node_skips_without_it():
    """No test of tests/ reaches Node without the Node skip (each named with its file, line and the first place that
    reaches Node), but NODE_REACHES_KEPT, whose entries are each still needed."""
    sources, tests = _real()
    found = sources.findings(tests)
    assert [f for f in found if (f[0], f[2]) not in NODE_REACHES_KEPT] == []
    assert {(file, test) for file, _, test, _ in found} == set(NODE_REACHES_KEPT)  # an exception no longer needed goes
