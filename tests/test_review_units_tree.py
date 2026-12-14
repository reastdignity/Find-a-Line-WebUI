"""Made-up git repositories for the tests of tools/review_units.py: a small tree with units, rules, a code map,
tests and a viewer file, committed with fixed dates. No real file, fault or place of this project is named."""

import json
import os
import subprocess
import sys
import textwrap

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))

GIT = ["git", "-c", "user.name=Review Test", "-c", "user.email=review-test@example.invalid", "-c",
       "commit.gpgsign=false", "-c", "core.autocrlf=false", "-c", "init.defaultBranch=main", "-c", "tag.gpgsign=false"]

ALPHA = textwrap.dedent('''\
    """Alpha: made-up code."""
    import os

    LIMIT = 3


    def outer(x):
        """Adds one, by an inner helper."""
        def inner(y):
            return y + 1
        return inner(x)


    class Box:
        """A made-up container."""
        size = 2

        def grow(self, n):
            return self.size + n

        def shrink(self, n):
            return self.size - n


    def long_one(n):
        total = 0
    ''') + "".join(f"    total += {i}\n" for i in range(45)) + "    return total\n"

BETA = textwrap.dedent('''\
    import json
    from core import alpha


    def save(path, data):
        with open(path, "w") as f:
            json.dump(data, f)


    def load(path):
        try:
            with open(path) as f:
                return json.load(f)
        except Exception:
            return None


    def use():
        return alpha.outer(2)
    ''')

APP = textwrap.dedent('''\
    """A made-up web app read as two halves."""


    def helper():
        return 1


    def create_app():
        app = object()

        def guard():
            return True

        @route("/api/first")
        def first():
            return 1

        @route("/api/second")
        def second():
            return 2

        return app


    class Hub:
        def send(self):
            return 0
    ''')

GADGET = textwrap.dedent('''\
    """A made-up tool."""
    import subprocess


    def main():
        subprocess.run(["echo", "x"])
        return 0


    if __name__ == "__main__":
        main()
    ''')

WIDGET = textwrap.dedent('''\
    export function draw(n: number): number {
      const twice = (k: number) => k * 2;
      return twice(n);
    }

    export class Panel {
      open(): void {
        window.addEventListener("resize", () => {});
      }
    }
    ''')

RULE = textwrap.dedent('''\
    ---
    paths:
      - "core/**"
    ---
    # Core

    ## Must stay in sync

    - `LIMIT` in `core/alpha.py` and `limit` in `viewer/src/widget.ts`: the same number.
    - The saved file of `core/beta.py` (`save`) and its reader `load`.

    ## Pitfalls

    - Nothing.
    ''')

TEST_ALPHA = textwrap.dedent('''\
    from core import alpha


    def test_outer(monkeypatch):
        monkeypatch.setattr(alpha, "LIMIT", 4)
        assert alpha.outer(1) == 2
    ''')


def unit_map(**changes):
    """The map of the made-up tree: U1 the core, U2 the app read as two halves, U3 the tool, U4 the viewer."""
    units = [
        {"id": "U1", "name": "Core", "area": "core", "read": "tier 2", "order": 1, "effort": "medium",
         "rules": ["core-rule"], "code_map": "core.md", "tests": ["alpha"], "patterns": ["core/*.py"]},
        {"id": "U2", "name": "App", "area": "web", "read": "tier 2", "order": 2, "effort": "high",
         "rules": [], "code_map": "core.md", "tests": [], "patterns": ["web/app.py"],
         "parts": ["U2a, from the top to create_app's nested function first: helper, create_app's set-up",
                   "U2b, from the route /api/second to the end: the second route, Hub"]},
        {"id": "U3", "name": "Gadget", "area": "tools", "read": "stage 3", "effort": "medium",
         "rules": [], "code_map": "core.md", "tests": [], "patterns": ["tools/gadget.py"]},
        {"id": "U4", "name": "Viewer", "area": "viewer", "read": "tier 3", "order": 3, "effort": "medium",
         "rules": [], "code_map": "core.md", "tests": [], "patterns": ["viewer/src/**"]},
    ]
    outside = {"tests": {"patterns": ["tests/**"]}, "docs": {"patterns": ["docs/**"]},
               "instructions": {"patterns": [".claude/**", ".gitignore"]}}
    data = {"about": "made up", "commit": None, "units": units, "outside": outside}
    for key, value in changes.items():
        data[key] = value
    return data


FILES = {
    "core/alpha.py": ALPHA,
    "core/beta.py": BETA,
    "web/app.py": APP,
    "tools/gadget.py": GADGET,
    "viewer/src/widget.ts": WIDGET,
    ".claude/rules/core-rule.md": RULE,
    "docs/code-map/core.md": "# Core\n\n`outer` and `gone_name` live here; see `tools/gadget.py`.\n",
    "tests/test_alpha.py": TEST_ALPHA,
    ".gitignore": "/local/\n",
}


def git(repo, *args, date="2026-01-01T12:00:00", check=True):
    env = dict(os.environ, GIT_AUTHOR_DATE=date + " +0000", GIT_COMMITTER_DATE=date + " +0000")
    result = subprocess.run(GIT + ["-C", str(repo), *args], capture_output=True, encoding="utf-8", env=env)
    if check and result.returncode != 0:
        raise AssertionError(f"git {args}: {result.stderr}")
    return result.stdout.strip()


def write(repo, files):
    for path, text in files.items():
        full = os.path.join(str(repo), *path.split("/"))
        if text is None:
            if os.path.exists(full):
                os.remove(full)
            continue
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)


def commit(repo, files, message, date="2026-01-01T12:00:00"):
    write(repo, files)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message, date=date)
    return git(repo, "rev-parse", "HEAD")


def make_repo(tmp_path, files=None, the_map=None):
    """A repository with the made-up tree (and `files` on top) in one commit; the map written outside it.
    Returns (repo, map_path, commit)."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    tree = dict(FILES)
    tree.update(files or {})
    sha = commit(repo, tree, "The made-up tree")
    map_path = tmp_path / "units.json"
    map_path.write_text(json.dumps(the_map or unit_map()), encoding="utf-8")
    return repo, str(map_path), sha


def run(capsys, *argv):
    """tools/review_units.py's main with these arguments: (exit status, stdout, stderr)."""
    import review_units
    code = review_units.main([str(a) for a in argv])
    out = capsys.readouterr()
    return code, out.out, out.err
