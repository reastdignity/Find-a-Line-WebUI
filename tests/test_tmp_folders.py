"""What is left of a test's tmp_path once the test has passed (pyproject's tmp_path_retention_policy and
conftest's pytest_runtest_teardown): its files are gone, its numbered folder stays, so no later test gets its
path. The tests run in the file's order (the full run's `--dist loadfile` keeps a file on one worker)."""

import os

import pytest

SEEN = []


@pytest.mark.parametrize("case", ["first", "second"])
def test_a_passed_tests_files_are_removed(tmp_path, case):
    (tmp_path / "kept.bin").write_bytes(b"x" * 1024)
    for folder in SEEN:  # the earlier case's: empty, and not this one's
        assert os.path.isdir(folder) and os.listdir(folder) == [] and folder != str(tmp_path)
    SEEN.append(str(tmp_path))


def test_the_patches_of_a_test_are_undone_first(tmp_path, monkeypatch):
    """A patch of a function shutil.rmtree calls does not reach the removal of the folder when the test undoes it
    itself (monkeypatch.context): monkeypatch's own teardown may come after tmp_path's (an autouse fixture that
    asked for monkeypatch first), as in tests/test_regression_harness.py's test of os.walk."""
    (tmp_path / "file").write_bytes(b"x")
    with monkeypatch.context() as patch:
        patch.setattr(os, "walk", lambda top: iter(()))
        assert list(os.walk(str(tmp_path))) == []
    SEEN.append(str(tmp_path))


def test_the_folders_of_this_file_are_all_empty(tmp_path):
    if len(SEEN) < 3:
        pytest.skip("run alone: it reads the folders of the file's earlier tests")
    assert len(SEEN) == 3 and len(set(SEEN)) == 3
    assert all(os.path.isdir(folder) and os.listdir(folder) == [] for folder in SEEN)
