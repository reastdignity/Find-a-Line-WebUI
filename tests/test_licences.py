"""viewer/dist/THIRD-PARTY-LICENSES.txt and viewer/licences.mjs, which writes it (called by build.mjs).

The committed file against the lock file, walked here in Python and not by the module (so the module is not its own
only judge): the packages it names, and a real text under each. The module on made-up trees: what it lists and every
case that must stop the build. That a build names every package esbuild bundled is checked by the build itself, which
tests/test_viewer.py::test_bundle_is_built_from_sources runs on the real sources."""

import json
import os
import pathlib
import re
import shutil
import subprocess

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIEWER = os.path.join(REPO, "viewer")
EXCLUDE = (r"^typescript@", r"^@typescript/", r"^@types/")       # build.mjs's
COPIED = {"@mapbox/martini@0.2.0"}                                # code copied into src: licences/martini.txt

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")


def _blocks():
    with open(os.path.join(VIEWER, "dist", "THIRD-PARTY-LICENSES.txt"), encoding="utf-8", newline="") as f:
        text = f.read()
    assert "\r" not in text and text.endswith("\n") and not text.endswith("\n\n")
    head, *blocks = text.split("\n\n-----------\n\n")
    assert "\n" not in head
    found = []
    for block in blocks:
        m = re.match(r"The following npm packages? may be included in this product:\n\n((?: - \S+\n)+)\n"
                     r"(?:This package contains|These packages each contain) the following license:\n\n", block)
        assert m, block[:120]
        found.append((re.findall(r" - (\S+)\n", m.group(1)), block[m.end():]))
    return found


def _runtime_packages():
    """package-lock.json from the root's dependencies, each resolved at the nearest node_modules upwards, through
    dependencies (must be there), optional and peer ones (may be absent); an excluded package ends its branch."""
    with open(os.path.join(VIEWER, "package-lock.json"), encoding="utf-8") as f:
        packages = json.load(f)["packages"]
    found, seen = set(), set()
    todo = [("", name, True) for name in packages[""].get("dependencies", {})]
    while todo:
        start, name, needed = todo.pop()
        at = start
        while True:
            path = (at + "/" if at else "") + "node_modules/" + name
            if path in packages or not at:
                break
            at = at[:at.rfind("/node_modules/")] if "/node_modules/" in at else ""
        if path not in packages:
            assert not needed, f"{name} of {start or 'the root'} is not in the lock file"
            continue
        if path in seen:
            continue
        seen.add(path)
        entry = packages[path]
        ident = f"{name}@{entry['version']}"
        if any(re.search(pattern, ident) for pattern in EXCLUDE):
            continue
        found.add(ident)
        todo += [(path, dep, True) for dep in entry.get("dependencies", {})]
        todo += [(path, dep, False) for key in ("optionalDependencies", "peerDependencies") for dep in entry.get(key, {})]
    return found


def test_file_names_the_lock_files_runtime_packages():
    named = [name for names, _ in _blocks() for name in names]
    assert len(named) == len(set(named))
    assert set(named) - COPIED == _runtime_packages()
    assert COPIED <= set(named)
    firsts = [names[0] for names, _ in _blocks() if not set(names) & COPIED]
    assert firsts == sorted(firsts) and all(names == sorted(names) for names, _ in _blocks())


def test_every_package_has_a_text_not_a_licences_name():
    """A licence's name alone ("BSD-3-Clause", what pmtiles had until 2026-12-02) is no notice: each block holds a
    text with a copyright line or the licence's own terms."""
    for names, text in _blocks():
        assert len(text) > 300, names
        assert re.search(r"copyright|public domain|permission", text, re.I), names


def test_hand_kept_texts_name_their_source():
    """Every text kept by hand in viewer/licences/ is named in its README.md with where it came from."""
    folder = os.path.join(VIEWER, "licences")
    with open(os.path.join(folder, "README.md"), encoding="utf-8") as f:
        readme = f.read()
    kept = [name for name in os.listdir(folder) if name.endswith(".txt")]
    assert kept
    for name in kept:
        assert re.search(rf"^- `{re.escape(name)}`: .*https://\S+", readme, re.M), name


def _tree(tmp_path, packages, files):
    """A made-up viewer folder: the lock file's `packages` and each package's files ({path: {file name: text}})."""
    (tmp_path / "package-lock.json").write_text(json.dumps({"packages": packages}), encoding="utf-8")
    for path, entry in packages.items():
        if not path:
            continue
        (tmp_path / path).mkdir(parents=True)
        name = path[path.rfind("node_modules/") + len("node_modules/"):]
        (tmp_path / path / "package.json").write_text(json.dumps({"name": name, "version": entry["version"]}))
        for file_name, text in files.get(path, {}).items():
            (tmp_path / path / file_name).write_bytes(text.encode())
    (tmp_path / "licences").mkdir()


def _run(tmp_path, **options):
    """licenceFile on the made-up folder: ({"text", "packages"}, None), or (None, the error's message)."""
    module = pathlib.Path(VIEWER, "licences.mjs").as_uri()
    script = f"""
import {{ licenceFile }} from {json.dumps(module)};
const o = JSON.parse(process.argv[1]);
try {{
  console.log(JSON.stringify(licenceFile({{ ...o, exclude: (o.exclude ?? []).map((p) => new RegExp(p)) }})));
}} catch (error) {{ console.log(JSON.stringify({{ error: error.message }})); }}"""
    options = {"root": ".", "byHand": "licences", **options}
    done = subprocess.run(["node", "--input-type=module", "-e", script, json.dumps(options)], cwd=tmp_path,
                          capture_output=True, text=True, encoding="utf-8", check=True)
    result = json.loads(done.stdout)
    return (None, result["error"]) if "error" in result else (result, None)


MIT_A = "MIT License\n\nCopyright (c) A\n\nPermission is hereby granted."
MIT_B = "MIT License\r\n\r\nCopyright (c) B\r\n\r\nPermission is hereby granted.\r\n\r\n"


@needs_node
def test_the_walk_the_texts_and_the_blocks(tmp_path):
    packages = {
        "": {"dependencies": {"a": "1", "@s/b": "1", "typed": "1"}, "devDependencies": {"tool": "1"}},
        "node_modules/a": {"version": "1.0.0", "dependencies": {"c": "^1"}, "peerDependencies": {"absent": "*"}},
        "node_modules/a/node_modules/c": {"version": "1.5.0"},                 # a's own copy
        "node_modules/c": {"version": "2.0.0"},                                # @s/b's
        "node_modules/@s/b": {"version": "1.0.0", "dependencies": {"c": "^2"}, "optionalDependencies": {"z": "1"}},
        "node_modules/z": {"version": "1.0.0", "optional": True},
        "node_modules/typed": {"version": "1.0.0", "dependencies": {"only-typed": "1"}},
        "node_modules/only-typed": {"version": "1.0.0"},                       # reached through an excluded one only
        "node_modules/tool": {"version": "1.0.0", "dev": True},
    }
    files = {
        "node_modules/a": {"LICENSE": MIT_A, "NOTICE.txt": "A's notice\n", "license-check.js": "code"},
        "node_modules/a/node_modules/c": {"LICENCE.md": MIT_B},
        "node_modules/c": {"LICENSE.txt": MIT_B.replace("\r\n", "\n")},        # the same text, other line endings
        "node_modules/@s/b": {"COPYING": "B's terms\n"},
        "node_modules/z": {"license": "Z's terms"},
    }
    _tree(tmp_path, packages, files)
    (tmp_path / "copied.txt").write_bytes(b"A whole block, as written by hand\r\n")
    result, error = _run(tmp_path, exclude=["^typed@"], append=["copied.txt"],
                         bundled=["node_modules/a/index.js", "node_modules/a/node_modules/c/x/y.js", "src/main.ts",
                                  "node_modules/@s/b/dist/b.js"])
    assert error is None
    assert result["packages"] == ["@s/b@1.0.0", "a@1.0.0", "c@1.5.0", "c@2.0.0", "z@1.0.0"]
    rule = "\n\n-----------\n\n"
    one = "The following npm package may be included in this product:\n\n - {}\n\nThis package contains the following license:\n\n{}"
    assert result["text"] == rule.join([
        "The licences of the third-party libraries in the files of this folder.",
        one.format("@s/b@1.0.0", "B's terms"),
        one.format("a@1.0.0", MIT_A + "\n\nWith the following notices:\n\nA's notice"),
        "The following npm packages may be included in this product:\n\n - c@1.5.0\n - c@2.0.0\n\n"
        "These packages each contain the following license:\n\n" + MIT_B.replace("\r\n", "\n").strip(),
        one.format("z@1.0.0", "Z's terms"),
        "A whole block, as written by hand",
    ]) + "\n"


@needs_node
def test_what_stops_the_build(tmp_path):
    packages = {
        "": {"dependencies": {"a": "1", "@s/bare": "1"}, "devDependencies": {"tool": "1"}},
        "node_modules/a": {"version": "1.0.0"},
        "node_modules/@s/bare": {"version": "2.1.0"},
        "node_modules/tool": {"version": "1.0.0", "dev": True},
    }
    _tree(tmp_path, packages, {"node_modules/a": {"LICENSE": MIT_A}, "node_modules/tool": {"LICENSE": MIT_A}})
    # a package without a licence file: its name alone is never written
    result, error = _run(tmp_path)
    assert result is None and "no licence file in @s/bare@2.1.0" in error and "@s__bare@2.1.0.txt" in error
    # the text kept by hand, under the package's version
    (tmp_path / "licences" / "@s__bare@2.1.0.txt").write_text("Bare's terms\n")
    result, error = _run(tmp_path)
    assert error is None and "Bare's terms" in result["text"]
    # a dev dependency that src imports is bundled without being named
    result, error = _run(tmp_path, bundled=["node_modules/tool/index.js"])
    assert result is None and "bundled, but not among the runtime dependencies" in error and "tool@1.0.0" in error
    # so is a package an exclude pattern drops
    result, error = _run(tmp_path, exclude=["^a@"], bundled=["node_modules/a/index.js"])
    assert result is None and "a@1.0.0" in error
    # a hand-kept text of another version (the package was upgraded), or of a package that has its own file
    os.rename(tmp_path / "licences" / "@s__bare@2.1.0.txt", tmp_path / "licences" / "@s__bare@2.0.0.txt")
    result, error = _run(tmp_path)
    assert result is None and "no licence file in @s/bare@2.1.0" in error
    os.rename(tmp_path / "licences" / "@s__bare@2.0.0.txt", tmp_path / "licences" / "@s__bare@2.1.0.txt")
    (tmp_path / "licences" / "a@1.0.0.txt").write_text("stale\n")
    result, error = _run(tmp_path)
    assert result is None and "a@1.0.0.txt" in error and "belongs to no package" in error
    os.remove(tmp_path / "licences" / "a@1.0.0.txt")
    # a package of one platform
    packages["node_modules/a"]["os"] = ["win32"]
    (tmp_path / "package-lock.json").write_text(json.dumps({"packages": packages}))
    result, error = _run(tmp_path)
    assert result is None and "a@1.0.0 is a package of one platform" in error
    # a dependency the lock file does not hold
    del packages["node_modules/a"]
    (tmp_path / "package-lock.json").write_text(json.dumps({"packages": packages}))
    result, error = _run(tmp_path)
    assert result is None and "package-lock.json has no a" in error
