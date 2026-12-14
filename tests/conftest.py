"""Fixtures shared by the test modules."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# The app's modules for the fixtures below, also when only a module that imports none of them runs
# (the CI's monitoring job: tests/test_monitoring.py alone)
sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from http_server import HttpServer  # noqa: E402
import browser_hosts  # noqa: E402

# The processes the tests start write their output as they would for a user: in the code page when it is
# redirected, until the entry point sets UTF-8 itself (progress.utf8_output; tests/test_entry_points.py).
# A PYTHONIOENCODING of the calling shell hid the quick lane's "km²" from the tests (4901833)
for _name in ("PYTHONIOENCODING", "PYTHONUTF8"):
    os.environ.pop(_name, None)
os.environ["FINDALINE_MIRROR_URL"] = "off"  # no test asks the project's data server (a test may set a local one)
# No test merges the shipped list of the USA's unlisted 1 m files (real URLs) into its answers; its own tests set it
os.environ["FINDALINE_USA_UNLISTED_SHIPPED"] = "off"
# No renewal (sources/renewal.py) lists USGS's bucket and index (the real addresses): a test that wants the list made
# sets "" and serves both itself
os.environ["FINDALINE_USA_UNLISTED_RENEW"] = "off"


def pytest_configure(config):
    """The tests' browsers ask no outside host, and a test whose page asks a host off the allowed list fails naming it
    (tests/browser_hosts.py: Playwright's launches wrapped, the guard's hooks; headless Edge's command lines carry
    browser_hosts.edge_offline() themselves)."""
    if not config.pluginmanager.has_plugin("browser_hosts"):
        config.pluginmanager.register(browser_hosts, "browser_hosts")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item):
    """A passed test's tmp_path is removed as the test ends (pyproject's tmp_path_retention_policy; the sizes:
    docs/known-bugs.md, "A full pytest's temporary folder"), and made again here, empty: pytest numbers a new
    folder after the ones that exist, so without it the next test of the same name (a parametrized one) gets
    the same path, and what the process remembers by a path (ZipDirectories._tables: a kept file's table by
    its path) is the earlier test's (tests/test_bremen.py's file check asked the earlier case's server).

    The removal runs while the test's monkeypatch still holds (the autouse fixtures below ask for monkeypatch
    before any test's tmp_path): a test that patches a function shutil.rmtree calls (os.walk, os.scandir, os.lstat,
    os.open, os.unlink, os.rmdir, ...) with another signature undoes it itself, in monkeypatch.context()
    (tests/test_tmp_folders.py)."""
    folder = (getattr(item, "funcargs", None) or {}).get("tmp_path")
    try:
        return (yield)
    finally:
        if folder is not None:
            os.makedirs(folder, exist_ok=True)


NOMINATIM_OFF = "off://nominatim.test/"  # no adapter of requests takes it: an InvalidSchema at once, no socket opened


@pytest.fixture(scope="session", autouse=True)
def no_real_nominatim():
    """No test asks the real Nominatim from pytest's own process (a web app or a worker that a test starts as a
    process of its own reads osm.py's addresses): osm's three addresses (reverse, search, lookup) are NOMINATIM_OFF
    for the whole session, so a lookup that reaches the request fails at once as a requests error (a run's name is
    then its coordinates). A test that serves Nominatim patches above the request (osm._ask, osm.reverse, osm.search,
    osm.lookup, runs.place_name) or sets an address to its own server.

    For the session, not per test: a search whose download fails leaves its name lookup running in a daemon thread
    (docs/known-bugs.md, "A search whose download fails leaves its name lookup running"), and the lookup's second
    request waits a second for its turn, so it comes after the test that started it has ended. An address put back
    at that test's teardown would be the real one by then, asked from a later test: under tests/test_stack.py's
    guard of outside hosts that was an error of test_counts_at_both_record_paths_never_stale (CI's Ubuntu jobs of
    47285385377 and 47322488667; the guard printed the thread, search._Background's)."""
    import osm
    real = osm.NOMINATIM_URL, osm.SEARCH_URL, osm.LOOKUP_URL
    osm.NOMINATIM_URL, osm.SEARCH_URL, osm.LOOKUP_URL = (NOMINATIM_OFF + "reverse", NOMINATIM_OFF + "search",
                                                         NOMINATIM_OFF + "lookup")
    yield
    osm.NOMINATIM_URL, osm.SEARCH_URL, osm.LOOKUP_URL = real


@pytest.fixture
def http_server(monkeypatch):
    """A local HTTP server (tests/http_server.py); requests to it never go through a proxy
    (some tests set HTTP_PROXY to a dead one to keep the code offline)."""
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    server = HttpServer()
    yield server
    server.close()


@pytest.fixture(autouse=True)
def no_host_rates(request, monkeypatch):
    """No waiting for the turns of sources.net.rate_turn (HOST_RATES_OF emptied), so a test that
    names a real host with a rate (the probe's swisstopo addresses) neither waits nor writes to the
    machine's shared bucket; tests/test_rates.py keeps the rates and moves the bucket into tmp_path."""
    if request.module.__name__.endswith(("test_rates", "test_mirror_pairs")):  # the latter reads the mirror's rate
        yield
        return
    from sources import net
    monkeypatch.setattr(net, "HOST_RATES_OF", {})
    yield


@pytest.fixture(autouse=True)
def not_the_public_worker(monkeypatch):
    """A test that calls a phase of the public worker in the test's process (jobs.run_phase, run_quick with
    public=True) sets sources.choose.PUBLIC_SITE: every test starts as the local app, so a later auto test in the
    same process still chooses the held sources (sources.HELD_SOURCES)."""
    from sources import choose
    monkeypatch.setattr(choose, "PUBLIC_SITE", False)


@pytest.fixture(autouse=True)
def no_service_counts():
    """A test that calls a phase of the worker in the test's process (jobs.run_phase) turns the
    counting of servicecounts on: it is off again after every test, so no later test counts into
    a data folder that is gone."""
    yield
    module = sys.modules.get("servicecounts")
    if module is not None:
        module.disable()


@pytest.fixture(autouse=True)
def no_nominatim_quota():
    """A test that calls a phase of the public worker or a quick task in the test's process leaves
    osm.BEFORE_REQUEST set (jobs.nominatim_quota), which counts a user's Nominatim requests in the test's
    jobs.sqlite: unset after every test, so no later test's place name counts into a data folder that is gone
    (on Linux "no such table: usage" in tests/test_public.py::test_lines_limit_counts_earlier_tiles, once a
    passed test's tmp_path was removed; before, it counted into the earlier test's database unseen)."""
    yield
    module = sys.modules.get("osm")
    if module is not None:
        module.BEFORE_REQUEST = None
