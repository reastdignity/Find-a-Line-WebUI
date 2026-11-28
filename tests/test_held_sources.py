"""The sources held off the public site until the user's word (sources.HELD_SOURCES: Japan's, the user, 2026-11-28):
the public worker's auto never chooses them, the public form offers them to administrators only, profiles and 3D
views of their runs are for administrators only, the coverage map leaves them out and the area download keeps their
rows. Locally nothing changes. Offline: no request is made."""

import json
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))
import area_rows as ar  # noqa: E402
import coverage_data  # noqa: E402
import sources as src  # noqa: E402
import web  # noqa: E402

TOKYO = (35.6892, 139.6922)  # Shinjuku


def no_request(*args, **kwargs):
    raise AssertionError("a request")


@pytest.fixture
def in_tokyo(monkeypatch):
    """Nominatim's answers for a point in Tokyo (JP-13), without a request; the flag as each test sets it."""
    monkeypatch.setattr(src.choose, "country_code", lambda lat, lon, cache_dir: "jp")
    monkeypatch.setattr(src.choose, "region_codes", lambda lat, lon, cache_dir, code: ("jp-13",))
    monkeypatch.setattr(src.net, "_get", no_request)
    monkeypatch.setattr(src.choose, "PUBLIC_SITE", False)


def test_the_held_sources_are_japans():
    held = {sid for sid, source in src.SOURCES.items() if "jp" in source.countries}
    assert set(src.HELD_SOURCES) == held and len(held) == 14
    assert not set(src.HELD_SOURCES) & set(web.ADMIN_SOURCES)
    assert set(web.admin_sources()) == set(web.ADMIN_SOURCES) | held


def test_auto_locally_takes_tokyo(in_tokyo, tmp_path):
    assert src.choose_source("auto", *TOKYO, str(tmp_path)) == (src.SOURCES["tokyo"], "the centre is in JP-13")


def test_auto_on_the_public_site_never_takes_a_held_source(in_tokyo, monkeypatch, tmp_path):
    """The public worker (jobs.run_phase, run_quick set the flag): auto falls back to the global data and says why;
    a held source named (the form offers it to administrators only) is used."""
    monkeypatch.setattr(src.choose, "PUBLIC_SITE", True)
    assert src.choose_source("auto", *TOKYO, str(tmp_path)) == (
        src.SOURCES["europe"], "the centre is in JP-13, but tokyo is not offered on this site yet")
    assert src.choose_source("tokyo", *TOKYO, str(tmp_path)) == (src.SOURCES["tokyo"], "--source tokyo")


def test_auto_elsewhere_on_the_public_site_as_before(monkeypatch, tmp_path):
    """Only the held sources are skipped: a point in Poland takes geoportal on the public site too."""
    monkeypatch.setattr(src.choose, "country_code", lambda lat, lon, cache_dir: "pl")
    monkeypatch.setattr(src.net, "_get", no_request)
    monkeypatch.setattr(src.choose, "PUBLIC_SITE", True)
    assert src.choose_source("auto", 50.1559508, 19.7562722, str(tmp_path))[0].id == "geoportal"


def _sources_of(fields):
    return next(f for f in fields if f["name"] == "source")["choices"]


def test_the_public_form_offers_them_to_administrators_only():
    """web.schema with the hidden sources of a user who is no administrator (create_app's hidden_sources) leaves
    every held source out; an administrator's and the local form keep them."""
    public = _sources_of(web.schema(hidden_sources=web.admin_sources()))
    assert not set(public) & set(src.HELD_SOURCES) and "geoportal" in public
    assert set(src.HELD_SOURCES) <= set(_sources_of(web.schema()))
    request = {"params": {"lat": TOKYO[0], "lon": TOKYO[1], "source": "tokyo"}}
    with pytest.raises(web.messages.UserError, match="source: one of"):
        web.check_request(request, hidden_sources=web.admin_sources())
    assert web.check_request(request)["params"]["source"] == "tokyo"  # an administrator's, the local app's


def test_profiles_of_their_runs_for_administrators_only(tmp_path):
    folder = tmp_path / "runs" / "r1"
    folder.mkdir(parents=True)
    meta = {"id": "r1", "name": "A run", "created": "2026-11-28T10:00:00+00:00", "source": {"id": "tokyo"},
            "params": {"max_length": 100.0},
            "area": {"type": "circle", "lat": TOKYO[0], "lon": TOKYO[1], "radius": 150.0}, "store": {"lines": 7}}
    (folder / "run.json").write_text(json.dumps(meta), encoding="utf-8")
    points = [TOKYO[0], TOKYO[1], TOKYO[0] + 0.0003, TOKYO[1]]
    assert web.profile_problem(str(folder), points).code == "profile_admin_only"
    assert web.profile_problem(str(folder), points, patch=True).code == "patch_admin_only"
    assert web.profile_problem(str(folder), points, admin=True) is None


def test_the_coverage_map_leaves_them_out_and_the_downloads_keep_them():
    areas = coverage_data.coverage()["areas"]
    held_areas = {area for sid in src.HELD_SOURCES for area in src.SOURCES[sid].map_areas()}
    assert len(held_areas) == 14 and not held_areas & set(areas)
    assert "hk" in areas  # Hong Kong is no held source
    rows = {row.name: row.source for row in ar.catalogue() if row.source in src.HELD_SOURCES}
    assert set(rows.values()) == set(src.HELD_SOURCES) and len(rows) == 14 and rows["japan-tokyo"] == "tokyo"
