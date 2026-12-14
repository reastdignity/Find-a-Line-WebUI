"""No test asks the real Nominatim (tests/conftest.py's no_real_nominatim): the addresses are off for the whole
session, also for a lookup a test left running in a thread."""

import threading

import pytest
import requests

from http_server import only_local_hosts


def test_the_addresses_are_off_for_the_session():
    import osm
    from conftest import NOMINATIM_OFF
    assert osm.NOMINATIM_URL == NOMINATIM_OFF + "reverse" and osm.SEARCH_URL == NOMINATIM_OFF + "search"
    assert osm.LOOKUP_URL == NOMINATIM_OFF + "lookup"
    # every Nominatim address of osm.py is one of the three (a new one joins the fixture)
    addresses = {v for k, v in vars(osm).items() if k.endswith("_URL") and isinstance(v, str) and "nominatim" in v}
    assert addresses == {NOMINATIM_OFF + "reverse", NOMINATIM_OFF + "search", NOMINATIM_OFF + "lookup"}


def test_a_lookup_fails_at_once_and_asks_no_host(tmp_path):
    """A run's name without a stand-in: no name (the search then names the run by its coordinates), and a search by
    name a requests error; neither resolves a host's name."""
    import osm
    import runs
    with only_local_hosts() as asked:
        assert runs.place_name(50.0, 19.0, str(tmp_path)) is None
        with pytest.raises(requests.RequestException):
            osm.search("Somewhere", str(tmp_path))
        with pytest.raises(requests.RequestException):
            osm.lookup("relation", 7118334, str(tmp_path))
    assert asked == []


def test_a_lookup_left_by_an_earlier_test_asks_no_host(tmp_path, monkeypatch):
    """What a test's teardown puts back is the session's address, not the real one: a thread that asks after a
    test's own address is gone (the name lookup a failed download leaves running) asks no outside host."""
    import osm
    import runs
    go, names = threading.Event(), []

    def lookup():
        go.wait(30)
        names.append(runs.place_name(50.0, 19.0, str(tmp_path)))

    with monkeypatch.context() as patch:  # a test that serves Nominatim itself, and its teardown
        patch.setattr(osm, "NOMINATIM_URL", "http://127.0.0.1:9/reverse")
        thread = threading.Thread(target=lookup, daemon=True)
        thread.start()
    with only_local_hosts() as asked:  # the next test, with the guard of outside hosts
        go.set()
        thread.join(60)
    assert not thread.is_alive() and names == [None] and asked == []
