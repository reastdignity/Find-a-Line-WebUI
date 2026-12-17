"""A tiled run in use, seen from the public site: it serves nothing of runs/_locks (the lock files of the tiled runs
in use, search._hold_run). The queue's side (two jobs of one request) is in tests/test_run_hold.py."""

import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cache  # noqa: E402
from test_public import (account_settings, clip_run, providers, run_people, settings, RUN_A)  # noqa: E402,F401


def test_the_public_site_serves_nothing_of_the_lock_folder(run_people, tmp_path):
    """/runs/_locks/<file> answers 404 to everyone, the owner of the run and an administrator too."""
    folder = tmp_path / "runs" / cache.RUN_LOCKS
    folder.mkdir()
    (folder / f"{RUN_A}.lock").write_bytes(b"")
    for who in ("a", "admin", "anonymous"):
        client = run_people[who]
        for path in (f"/runs/{cache.RUN_LOCKS}/{RUN_A}.lock", f"/runs/{cache.RUN_LOCKS}/map.html",
                     f"/runs/{cache.RUN_LOCKS}/"):
            assert client.get(path).status_code == 404, (who, path)
