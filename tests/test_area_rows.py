"""What the area download's window shows and does, without the window (tools/area_rows.py), offline: a row for every area
of the coverage map, the settings, where a row's tiles go, the links to a share, a detached start and a stop."""

import json
import os
import subprocess
import sys
import time

import psutil
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))
import area_download as ad  # noqa: E402
import area_rows as ar  # noqa: E402

UTAH = {"name": "utah", "title": "United States: Utah", "continent": "North America", "area": "osm:Utah",
        "source": "usa", "km2": 219900}


def _write(tmp_path, **more):
    settings = {"state_dir": str(tmp_path / "state"), "default_target": "cache",
                "targets": {"cache": {"data_dir": str(tmp_path / "app")},
                            "NAS": {"data_dir": str(tmp_path / "local"), "tiles": str(tmp_path / "share"),
                                    "min_free_gb": 200}}}
    settings.update(more)
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(settings), encoding="utf-8")
    return str(path)


@pytest.fixture
def settings(tmp_path):
    return ar.load_settings(_write(tmp_path, extra=[UTAH], rows={
        "poland": {"target": "NAS", "host_slots": ["opendata.geoportal.gov.pl=2"]}, "utah": {"target": "NAS"}}))


def _row(rows, name):
    return next(row for row in rows if row.name == name)


def test_every_area_of_the_map_is_a_row():
    """A new source's area without a name for Nominatim (sources.AREA_NAMES, which the country layer's territories
    read too) fails: it would be missing from the window. The areas of the sources held off the public site
    (sources.HELD_SOURCES) are rows too, though the map leaves them out."""
    import sources as src
    with open(os.path.join(ar.COVERAGE, "coverage.json"), encoding="utf-8") as f:
        areas = set(json.load(f)["areas"])
    areas |= {area for sid in src.HELD_SOURCES for area in src.SOURCES[sid].map_areas()}
    rows = ar.catalogue()
    assert set(src.AREA_NAMES) == set(areas)
    assert len(rows) == len(areas)
    assert len({row.name for row in rows}) == len(rows)
    for row in rows:
        assert row.title and row.area.startswith("osm:") and row.km2 > 0 and row.resolution > 0
        assert row.continent in ar.CONTINENTS


def test_the_names_of_the_downloads_that_ran():
    """A row's name is its state files' name: Poland's and Czechia's were started by hand under these."""
    rows = ar.catalogue()
    assert _row(rows, "poland").area == "osm:Polska" and _row(rows, "poland").source == "geoportal"
    assert _row(rows, "czechia").resolution == 2.0
    assert ar.slug("Germany: Baden-W\u00fcrttemberg") == "germany-baden-wurttemberg"
    assert ar.slug("\u00c5land") == "aland"


def test_a_region_takes_its_countrys_continent():
    rows = ar.catalogue()
    assert _row(rows, "spain-canary-islands").continent == "Europe"
    assert _row(rows, "norway-svalbard").continent == "Europe"
    assert _row(rows, "united-states-alaska").continent == "North America"
    assert _row(rows, "greenland").continent == "North America"
    assert _row(rows, "australia-tasmania").continent == "Oceania"


# The titles of the catalogue on 2026-11-15, before the window grouped by country: a row's name is slug(title), and the
# state files, tui-targets.json and the settings' rows are keyed by it (downloads were running under these names)
TITLES = [
    "Åland", "Australia", "Australia: Queensland", "Australia: Tasmania", "Austria", "Brazil", "Canada",
    "Canada: British Columbia", "Canada: Nunavut", "Cyprus", "Czechia", "Denmark", "Estonia", "Faroe Islands", "Finland",
    "France", "France: French Guiana", "France: Guadeloupe", "France: Martinique", "Germany: Baden-Württemberg",
    "Germany: Bavaria", "Germany: Berlin", "Germany: Brandenburg", "Germany: Hesse", "Germany: Lower Saxony",
    "Germany: Mecklenburg-Vorpommern", "Germany: North Rhine-Westphalia", "Germany: Rhineland-Palatinate",
    "Germany: Saarland", "Germany: Saxony", "Germany: Saxony-Anhalt", "Germany: Schleswig-Holstein", "Greenland",
    "Iceland", "Italy", "Italy: Aosta Valley", "Italy: Sardinia", "Italy: South Tyrol", "Italy: Trentino",
    "Italy: Tuscany", "Liechtenstein", "Luxembourg", "Malta", "Mexico", "Netherlands", "Netherlands: Bonaire",
    "Netherlands: Saba", "Netherlands: Sint Eustatius", "New Zealand", "Norway", "Norway: Jan Mayen", "Norway: Svalbard",
    "Poland", "Portugal: Madeira", "Puerto Rico", "Saint-Barthélemy", "Saint-Martin (France)",
    "Saint-Pierre and Miquelon", "Slovakia", "Slovenia", "Spain", "Spain: Canary Islands", "Switzerland",
    "U.S. Virgin Islands", "United Kingdom: England", "United Kingdom: Northern Ireland", "United Kingdom: Scotland",
    "United Kingdom: Wales", "United States", "United States: Alaska", "Uruguay"]


def test_names_and_titles_stay():
    """Grouping by country changes neither: new areas may come, these stay as they were."""
    rows = ar.catalogue()
    pairs = {(row.name, row.title) for row in rows}
    assert {(ar.slug(title), title) for title in TITLES} <= pairs
    assert all(row.name == ar.slug(row.title) for row in rows)
    assert {("aland", "Åland"), ("saint-martin-france", "Saint-Martin (France)"),
            ("u-s-virgin-islands", "U.S. Virgin Islands"), ("puerto-rico", "Puerto Rico")} <= pairs


def test_country_and_label_of_a_row():
    rows = ar.catalogue()
    assert (_row(rows, "germany-bavaria").country, _row(rows, "germany-bavaria").label) == ("Germany", "Bavaria")
    assert (_row(rows, "italy").country, _row(rows, "italy").label) == ("Italy", "Whole country · tinitaly")
    assert (_row(rows, "austria").country, _row(rows, "austria").label) == ("Austria", "Whole country · austria")
    assert (_row(rows, "greenland").country, _row(rows, "liechtenstein").country) == ("Greenland", "Liechtenstein")
    assert _row(rows, "france-guadeloupe").label == "Guadeloupe"


@pytest.mark.parametrize("name, country, continent", [
    ("saint-barthelemy", "France", "North America"), ("saint-martin-france", "France", "North America"),
    ("saint-pierre-and-miquelon", "France", "North America"), ("puerto-rico", "United States", "North America"),
    ("u-s-virgin-islands", "United States", "North America"), ("aland", "Finland", "Europe")])
def test_a_territory_sits_under_its_country_where_it_lies(name, country, continent):
    row = _row(ar.catalogue(), name)
    assert (row.country, row.continent) == (country, continent)
    assert row.label == row.title    # its own name


@pytest.mark.parametrize("name, continent", [
    ("france-guadeloupe", "North America"), ("france-martinique", "North America"),
    ("france-french-guiana", "South America"), ("france-reunion", "Africa"), ("france-mayotte", "Africa"), ("netherlands-bonaire", "North America"),
    ("netherlands-saba", "North America"), ("netherlands-sint-eustatius", "North America"),
    ("spain-canary-islands", "Europe"), ("portugal-madeira", "Europe"), ("norway-svalbard", "Europe"),
    ("norway-jan-mayen", "Europe"), ("united-states-alaska", "North America"), ("germany-bavaria", "Europe")])
def test_a_region_lies_on_its_continent(name, continent):
    """REGION_CONTINENTS where a region's outline names none and it is not on its country's continent."""
    assert _row(ar.catalogue(), name).continent == continent


def test_region_continents_name_regions_of_the_map():
    with open(os.path.join(ar.COVERAGE, "coverage.json"), encoding="utf-8") as f:
        areas = set(json.load(f)["areas"])
    import sources as src
    areas |= {area for sid in src.HELD_SOURCES for area in src.SOURCES[sid].map_areas()}  # rows, not on the map
    assert set(ar.REGION_CONTINENTS) <= areas
    assert set(ar.REGION_CONTINENTS.values()) <= set(ar.CONTINENTS)


def test_without_parents_every_code_is_its_own_country(monkeypatch):
    """Each territory a country of its own; PARENTS moves no row to another continent."""
    continents = {row.name: row.continent for row in ar.catalogue()}
    monkeypatch.setattr(ar, "PARENTS", {})
    rows = ar.catalogue()
    assert {row.name: row.continent for row in rows} == continents
    assert _row(rows, "puerto-rico").country == "Puerto Rico"
    assert _row(rows, "aland").label == "Whole country · finland"
    assert sum(row.continent == "Europe" for row in rows) == 53
    assert sum(row.continent == "North America" for row in rows) == 18
    assert sum(row.continent == "South America" for row in rows) == 3


def test_the_list_by_continent_with_its_settings(settings):
    rows = ar.rows_of(settings)
    assert [row.continent for row in rows] == sorted((row.continent for row in rows),
                                                     key=ar.CONTINENTS.index)
    assert sum(row.continent == "Oceania" for row in rows) == 4  # New Zealand, Tasmania, Queensland, Australia
    utah = _row(rows, "utah")
    assert (utah.title, utah.source, utah.resolution, utah.km2) == ("United States: Utah", "usa", 1.0, 219900)
    assert (utah.country, utah.label) == ("United States", "Utah")
    assert _row(rows, "poland").host_slots == ("opendata.geoportal.gov.pl=2",)


def test_the_order_continent_country_then_the_whole_country_first(settings):
    rows = ar.rows_of(settings)
    countries = [(row.continent, row.country) for row in rows]
    for key in set(countries):   # each country's rows together
        first = countries.index(key)
        assert countries[first:first + countries.count(key)] == [key] * countries.count(key)
    europe = list(dict.fromkeys(row.country for row in rows if row.continent == "Europe"))
    assert europe == sorted(europe, key=lambda name: ar.anyascii(name).lower())
    assert [row.label for row in rows if row.country == "Italy"] == [
        "Whole country · tinitaly", "Aosta Valley", "Sardinia", "South Tyrol", "Trentino", "Tuscany"]
    states = [row.name for row in rows if row.country == "United States"]
    assert len(states) == 54 and states[:4] == [
        "united-states", "united-states-alabama", "united-states-alaska", "united-states-arizona"]
    assert states[states.index("united-states-pennsylvania"):][:3] == [
        "united-states-pennsylvania", "puerto-rico", "united-states-rhode-island"]
    assert states[states.index("united-states-texas"):][:4] == [
        "united-states-texas", "u-s-virgin-islands", "utah", "united-states-vermont"]
    assert [row.label for row in rows if row.country == "Canada"][:5] == [
        "Whole country · canada (slow)", "Alberta · canada", "British Columbia", "British Columbia · canada",
        "Manitoba · canada"]
    assert [row.name for row in rows if row.country == "Finland"] == ["finland", "aland"]


def test_the_parts_of_a_country_wide_source():
    """The states of the USA and the provinces of Canada: rows of their country's source, no areas of the map. The
    names Nominatim reads as a city are spelled its way (checked 2026-11-18)."""
    rows = ar.parts()
    names = [row.name for row in rows]
    assert len(rows) == 63 and len(set(names)) == 63
    assert not set(names) & {row.name for row in ar.catalogue()}
    texas = _row(rows, "united-states-texas")
    assert (texas.title, texas.area, texas.source) == ("United States: Texas", "osm:Texas, United States", "usa")
    assert (texas.continent, texas.country, texas.label) == ("North America", "United States", "Texas")
    assert (texas.resolution, texas.surface, texas.km2) == (1.0, False, 676587)
    assert _row(rows, "united-states-new-york").area == "osm:New York State, United States"
    assert _row(rows, "united-states-washington").area == "osm:Washington State, United States"
    assert _row(rows, "united-states-district-of-columbia").area == "osm:District of Columbia, United States"
    assert sum(row.source == "usa" for row in rows) == 50 and "united-states-alaska" not in names
    alberta = _row(rows, "canada-alberta-nrcan")
    assert (alberta.title, alberta.area, alberta.source) == ("Canada: Alberta (NRCan)", "osm:Alberta, Canada", "canada")
    assert (alberta.continent, alberta.country, alberta.label) == ("North America", "Canada", "Alberta · canada")
    assert alberta.surface and sum(row.source == "canada" for row in rows) == 13
    # beside the regions of the map of the same provinces, which keep their names and sources
    assert _row(rows, "canada-british-columbia-nrcan").source == "canada"
    assert _row(ar.catalogue(), "canada-british-columbia").source == "british_columbia"
    assert _row(ar.catalogue(), "canada-nunavut").source == "nunavut" and "canada-nunavut-nrcan" in names


def test_the_country_wide_row_of_a_source_with_parts_says_slow():
    """The user's word of 2026-11-18: the row stays, marked, and the window says why before it starts it; no
    other row is marked. The label fits the window's 31 columns of a country's group."""
    rows = ar.catalogue() + ar.parts()
    usa, canada = _row(rows, "united-states"), _row(rows, "canada")
    assert (usa.label, canada.label) == ("Whole country · usa (slow)", "Whole country · canada (slow)")
    assert max(len(usa.label), len(canada.label)) <= 31
    assert [row.name for row in rows if row.label.endswith(ar.SLOW)] == ["canada", "united-states"]
    assert ar.slow_note(usa) == ("United States: one download of the whole country lists and checks all its tiles "
                                 "at every restart, and nothing of it is done before all of it. Its states are rows "
                                 "of their own.")
    assert ar.slow_note(canada).endswith("Its provinces and territories are rows of their own.")
    for name in ("italy", "poland", "united-states-texas", "united-states-alaska", "puerto-rico",
                 "canada-alberta-nrcan", "canada-british-columbia"):
        assert ar.slow_note(_row(rows, name)) is None
    assert usa.label.startswith(ar.WHOLE)    # still first in its country (order_of)


def test_a_part_that_ran_under_another_name_keeps_it(tmp_path):
    """Utah was downloaded as the settings' extra `utah`: the part has that name, never united-states-utah, and
    settings that still name the extra show the extra's row once."""
    names = [row.name for row in ar.parts()]
    assert "utah" in names and "united-states-utah" not in names
    assert all(row.name == ar.PART_NAMES.get(row.title, ar.slug(row.title)) for row in ar.parts())
    plain = ar.rows_of(ar.load_settings(_write(tmp_path)))
    assert len(plain) == len(ar.catalogue()) + 63 and len({row.name for row in plain}) == len(plain)
    assert (_row(plain, "utah").area, _row(plain, "utah").km2) == ("osm:Utah, United States", 212818)
    with_extra = ar.rows_of(ar.load_settings(_write(tmp_path, extra=[UTAH], rows={"utah": {"target": "NAS"}})))
    assert len(with_extra) == len(plain) and [row.name for row in with_extra].count("utah") == 1
    assert (_row(with_extra, "utah").area, _row(with_extra, "utah").km2) == ("osm:Utah", 219900)


@pytest.mark.parametrize("entry, country, label", [
    ({"title": "United States: Utah"}, "United States", "Utah"),
    ({"title": "United States: Utah", "country": "United States"}, "United States", "Utah"),
    ({"title": "Utah", "country": "United States"}, "United States", "Utah"),
    ({"title": "Poland"}, "Poland", "Whole country · usa"),
    ({"title": "Puerto Rico: San Juan"}, "United States", "Puerto Rico: San Juan"),
    ({"title": "Atlantis: North"}, "Atlantis: North", "Atlantis: North"),
    ({}, "the-alps", "the-alps"),   # no title: its name
])
def test_the_country_of_an_extra_row(tmp_path, entry, country, label):
    _check_extra(tmp_path, entry, country, label)


@pytest.mark.parametrize("entry, country, label", [
    ({"title": "Puerto Rico: San Juan", "country": "Puerto Rico"}, "United States", "San Juan"),
    ({"title": "Åland", "country": "Åland"}, "Finland", "Åland"),
    ({"title": "Mariehamn", "country": "Aland"}, "Finland", "Mariehamn"),
    ({"title": "Brittany", "country": "france"}, "France", "Brittany"),
    ({"title": "FRANCE: Brittany", "country": "FRANCE"}, "France", "Brittany"),
])
def test_an_extra_rows_country_goes_through_parents_and_spelling(tmp_path, entry, country, label):
    _check_extra(tmp_path, entry, country, label)


def test_a_title_that_is_a_territorys_name():
    assert ar._country_of("Åland") == ("Finland", "Åland")
    assert ar._country_of("Puerto Rico") == ("United States", "Puerto Rico")


def test_names_that_slug_alike_are_one_group(tmp_path):
    """The window's group ids are slugs: two spellings of one country (or continent) would be two groups of one id."""
    extra = [{"name": "brittany", "title": "Brittany", "country": "france", "continent": "Europe"},
             {"name": "corsica", "title": "Corsica", "country": "France", "continent": "europe"},
             {"name": "a1", "title": "Atlantis: North", "continent": "Lost"},
             {"name": "a2", "title": "x", "country": "ATLANTIS: north", "continent": "lost"}]
    settings = ar.load_settings(_write(tmp_path, extra=[{"area": "osm:X", "source": "usa", **e} for e in extra]))
    rows = ar.rows_of(settings)
    for name in ("brittany", "corsica", "france"):
        assert (_row(rows, name).continent, _row(rows, name).country) == ("Europe", "France")
    assert {(_row(rows, name).continent, _row(rows, name).country) for name in ("a1", "a2")} == {
        ("Lost", "Atlantis: North")}
    keys = {(ar.slug(row.continent), ar.slug(row.country)): (row.continent, row.country) for row in rows}
    assert len(keys) == len({(row.continent, row.country) for row in rows})   # one spelling per slug


def test_a_continent_outside_the_list_sorts_last():
    def row(continent):
        return ar.Row("x", "X", continent, "X", "X", "osm:X", "usa", 1.0, False, 1)
    order = sorted([row("Other"), row("Africa"), row("Europe"), row("Asia")], key=ar.order_of)
    assert [r.continent for r in order] == ["Europe", "Asia", "Africa", "Other"]


def _check_extra(tmp_path, entry, country, label):
    settings = ar.load_settings(_write(tmp_path, extra=[{"name": "the-alps", "area": "osm:X", "source": "usa",
                                                         "continent": "Europe", **entry}]))
    row = _row(ar.rows_of(settings), "the-alps")
    assert (row.country, row.label, row.title) == (country, label, entry.get("title", "the-alps"))


def test_a_row_may_ask_another_resolution(tmp_path):
    settings = ar.load_settings(_write(tmp_path, rows={"austria": {"resolution": 2}}))
    assert _row(ar.rows_of(settings), "austria").resolution == 2.0


@pytest.mark.parametrize("more, text", [
    ({"default_target": "elsewhere"}, "no target named elsewhere"),
    ({"rows": {"poland": {"target": "elsewhere"}}}, "no target named elsewhere"),
    ({"targets": {"cache": {}}}, "needs state_dir and targets"),
    ({"targets": {}}, "needs state_dir and targets"),
])
def test_settings_that_cannot_be_used(tmp_path, more, text):
    with pytest.raises(ar.SettingsError, match=text):
        ar.load_settings(_write(tmp_path, **more))


def test_settings_file_unreadable(tmp_path):
    with pytest.raises(ar.SettingsError):
        ar.load_settings(str(tmp_path / "none.json"))
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")
    with pytest.raises(ar.SettingsError, match="not JSON"):
        ar.load_settings(str(tmp_path / "bad.json"))


@pytest.mark.parametrize("more, text", [
    ({"rows": {"atlantis": {}}}, "atlantis"),
    ({"extra": [{"name": "x", "area": "osm:X", "source": "no_such_source"}]}, "extra area x"),
])
def test_rows_that_cannot_be_used(tmp_path, more, text):
    with pytest.raises(ar.SettingsError, match=text):
        ar.rows_of(ar.load_settings(_write(tmp_path, **more)))


def test_the_target_of_a_row(settings):
    """The window's choice over the settings' over the default, kept when the window closes."""
    rows = ar.rows_of(settings)
    poland, austria = _row(rows, "poland"), _row(rows, "austria")
    assert ar.target_of(poland, settings, {}) == "NAS"
    assert ar.target_of(austria, settings, {}) == "cache"
    ar.save_target("austria", "NAS", settings)
    ar.save_target("poland", "cache", settings)
    chosen = ar.targets_chosen(settings)
    assert ar.target_of(poland, settings, chosen) == "cache"
    assert ar.target_of(austria, settings, chosen) == "NAS"


def test_a_target_that_went_away_is_forgotten(settings):
    ar.save_target("austria", "NAS", settings)
    del settings.targets["NAS"]
    assert ar.targets_chosen(settings) == {}


def test_free_space_of_a_share_out_of_reach(tmp_path):
    assert ar.free_gb(str(tmp_path)) > 0
    assert ar.free_gb(str(tmp_path / "away")) is None


def test_states_without_a_state_folder(settings):
    assert ar.states(settings) == {}


def test_states_by_name(settings):
    os.makedirs(settings.state_dir)
    ad.write_state(settings.state_dir, "poland", {"name": "poland", "stage": "stopped"})
    assert ar.states(settings)["poland"]["stage"] == "stopped"


def _nas(settings):
    return settings.targets["NAS"]


def _poland(settings):
    return _row(ar.rows_of(settings), "poland")


def test_a_target_on_this_disk_needs_no_links(settings):
    assert ar.links_of(_poland(settings), settings.targets["cache"]) == ([], None)


def test_links_of_the_tile_folders(settings):
    """One for each layer's folder, the folder at the same place on the share."""
    needed, problem = ar.links_of(_poland(settings), _nas(settings))
    assert problem is None
    assert [os.path.relpath(link.path, _nas(settings).data_dir) for link in needed] == [
        os.path.join("cache", "poland", "nmt"), os.path.join("cache", "poland", "nmpt")]
    assert [os.path.relpath(link.target, _nas(settings).tiles) for link in needed] == [
        os.path.join("poland", "nmt"), os.path.join("poland", "nmpt")]


def _linked(needed, target):
    return [os.path.relpath(link.target, target.tiles).replace("\\", "/") for link in needed]


def test_a_source_without_a_surface_model_has_one_link_of_its_own(settings):
    """... and its stand-in's: a pass of a state downloads the 10 m tiles too (Source.instead_without_data), and
    they belong on the share with the others."""
    needed, problem = ar.links_of(_row(ar.rows_of(settings), "utah"), _nas(settings))
    assert problem is None and _linked(needed, _nas(settings)) == ["usa/3dep-1m", "usa/3dep-opr", "usa/3dep-13/live"]
    # usa's terrain is a stack (wave B-2): the 1 m DEM's folder and OPR's, which a row fills over its holes
    assert ar.layer_folders("usa") == ["usa/3dep-1m", "usa/3dep-opr"]
    assert ar.stand_in_folders("usa") == ["usa/3dep-13/live"]


def test_the_stand_ins_folders_of_other_sources(settings):
    """Alaska's IfSAR; Ontario's stand-in `canada` (two models); none for a source without a stand-in; a stand-in
    never repeats a folder of the source's own."""
    rows = ar.rows_of(settings)
    assert ar.stand_in_folders("alaska") == ["usa/ifsar-5m"]
    needed, _ = ar.links_of(_row(rows, "united-states-alaska"), _nas(settings))
    # alaska's terrain is usa's stack since wave B-3: its row fetches OPR too ("Yes, as usa's rows do")
    assert ar.layer_folders("alaska") == ["usa/3dep-1m", "usa/3dep-opr"]
    assert _linked(needed, _nas(settings)) == ["usa/3dep-1m", "usa/3dep-opr", "usa/ifsar-5m"]
    assert ar.stand_in_folders("ontario") == ["canada/hrdem-1m-dtm/live", "canada/hrdem-1m-dsm/live"]
    assert ar.stand_in_folders("geoportal") == [] and ar.stand_in_folders("canada") == []
    for source in ("usa", "alaska", "ontario"):
        assert not set(ar.stand_in_folders(source)) & set(ar.layer_folders(source))


def test_a_stand_ins_folder_follows_the_rule_of_the_sources_own(settings, monkeypatch):
    """An empty folder gives way to its link; one with tiles on this disk stops the row, and every other row of
    the source with it (all the states share the folder: left there, each later state would fill this disk without
    a word); a link to another folder stops it too."""
    target = _nas(settings)
    rows = ar.rows_of(settings)
    utah, nevada = _row(rows, "utah"), _row(rows, "united-states-nevada")
    assert ar.link_folders("usa") == ["usa/3dep-1m", "usa/3dep-opr", "usa/3dep-13/live"]
    local = os.path.join(target.data_dir, "cache", "usa", "3dep-13", "live")
    os.makedirs(local)
    needed, problem = ar.links_of(utah, target)
    assert problem is None and _linked(needed, target) == ["usa/3dep-1m", "usa/3dep-opr", "usa/3dep-13/live"]
    assert not os.path.lexists(local)      # the empty folder removed for its link
    os.makedirs(local)
    open(os.path.join(local, "n38w110.tif"), "wb").close()
    share = os.path.join(target.tiles, "usa", "3dep-13", "live")
    for row in (utah, nevada):
        assert ar.links_of(row, target) == ([], (
            f"{local} holds tiles on this disk (those of usgs10m, which a download of usa fetches too): stop any "
            f"download that writes there, move them to {share}, then start again"))
    assert os.listdir(local) == ["n38w110.tif"]
    os.remove(os.path.join(local, "n38w110.tif"))
    os.rmdir(local)
    monkeypatch.setattr(os.path, "islink", lambda path: path == local)
    monkeypatch.setattr(os, "readlink", lambda path: r"\\other\share\usa\3dep-13\live")
    assert ar.links_of(utah, target) == ([], (
        f"{local} links to another folder (those of usgs10m, which a download of usa fetches too), not to {share}"))
    # the source's own folder: the same message without the stand-in's part
    monkeypatch.undo()
    own = os.path.join(target.data_dir, "cache", "usa", "3dep-1m")
    os.makedirs(own)
    open(os.path.join(own, "x.tif"), "wb").close()
    assert ar.links_of(utah, target) == ([], (
        f"{own} holds tiles on this disk: stop any download that writes there, move them to "
        f"{os.path.join(target.tiles, 'usa', '3dep-1m')}, then start again"))


def test_links_that_are_there_are_kept(settings, monkeypatch):
    needed, _ = ar.links_of(_poland(settings), _nas(settings))
    links = {link.path: link.target for link in needed}
    monkeypatch.setattr(os.path, "islink", lambda path: path in links)
    # As Windows gives them
    monkeypatch.setattr(os, "readlink", lambda path: "\\\\?\\UNC" + links[path][1:] if links[path][:2] == "\\\\"
                        else links[path])
    assert ar.links_of(_poland(settings), _nas(settings)) == ([], None)


def test_a_link_to_another_folder_stops_a_row(settings, monkeypatch):
    needed, _ = ar.links_of(_poland(settings), _nas(settings))
    monkeypatch.setattr(os.path, "islink", lambda path: path == needed[0].path)
    monkeypatch.setattr(os, "readlink", lambda path: os.path.join("elsewhere", "nmt"))
    links, problem = ar.links_of(_poland(settings), _nas(settings))
    assert links == [] and "another folder" in problem


def test_tiles_on_this_disk_stop_a_row(settings):
    """A link in their place would hide them."""
    needed, _ = ar.links_of(_poland(settings), _nas(settings))
    os.makedirs(needed[0].path)
    with open(os.path.join(needed[0].path, "tile.tif"), "wb") as f:
        f.write(b"x")
    links, problem = ar.links_of(_poland(settings), _nas(settings))
    assert links == [] and "holds tiles on this disk" in problem


def test_an_empty_folder_gives_way_to_its_link(settings):
    needed, _ = ar.links_of(_poland(settings), _nas(settings))
    os.makedirs(needed[0].path)
    assert ar.links_of(_poland(settings), _nas(settings)) == (needed, None)
    assert not os.path.exists(needed[0].path)


def test_a_new_cache_with_real_links_is_a_cache(settings):
    """The links are its first content: without LAYOUT before them the download's first pass refuses the cache."""
    needed, _ = ar.links_of(_poland(settings), _nas(settings))
    if ar.make_links(needed, settings.state_dir, elevated=lambda links, state_dir: None):
        pytest.skip("no symbolic links without an administrator here")
    cache_dir = needed[0].cache
    assert os.listdir(cache_dir)
    ar.cache.check_layout(cache_dir)      # exits for a cache of another layout
    assert ar.links_of(_poland(settings), _nas(settings)) == ([], None)
    with open(os.path.join(needed[0].path, "tile.tif"), "wb") as f:
        f.write(b"x")
    assert os.path.exists(os.path.join(needed[0].target, "tile.tif"))


def test_a_new_cache_is_marked_before_its_links(settings, monkeypatch):
    needed, _ = ar.links_of(_poland(settings), _nas(settings))
    order = []

    def linked(target, path, target_is_directory=False):
        order.append(os.path.exists(os.path.join(needed[0].cache, "LAYOUT")))
    monkeypatch.setattr(os, "symlink", linked)
    monkeypatch.setattr(os.path, "islink", lambda path: True)
    assert ar.make_links(needed, settings.state_dir, elevated=pytest.fail) == []
    assert order == [True, True]


def test_a_cache_of_another_layout_is_an_error_not_an_exit(settings):
    """The window's thread would end without a word."""
    needed, _ = ar.links_of(_poland(settings), _nas(settings))
    os.makedirs(needed[0].cache)
    with open(os.path.join(needed[0].cache, "old.txt"), "w", encoding="utf-8") as f:
        f.write("x")
    with pytest.raises(OSError, match="another layout"):
        ar.make_links(needed, settings.state_dir, elevated=pytest.fail)


def _privilege_error(*args, **kwargs):
    error = OSError("A required privilege is not held by the client")
    error.winerror = ar.ERROR_PRIVILEGE_NOT_HELD
    raise error


def test_links_without_a_window_when_the_system_allows(settings, monkeypatch):
    needed, _ = ar.links_of(_poland(settings), _nas(settings))
    made = {}
    monkeypatch.setattr(os, "symlink", lambda target, path, target_is_directory=False: made.update({path: target}))
    monkeypatch.setattr(os.path, "islink", lambda path: path in made)
    assert ar.make_links(needed, settings.state_dir, elevated=pytest.fail) == []
    assert made == {link.path: link.target for link in needed}
    assert all(os.path.isdir(link.target) for link in needed)


def test_links_by_one_uac_window_on_windows_without_the_privilege(settings, monkeypatch):
    needed, _ = ar.links_of(_poland(settings), _nas(settings))
    monkeypatch.setattr(os, "symlink", _privilege_error)
    made, calls = set(), []

    def elevated(links, state_dir):
        calls.append(list(links))
        made.update(link.path for link in links)
    monkeypatch.setattr(os.path, "islink", lambda path: path in made)
    assert ar.make_links(needed, settings.state_dir, elevated=elevated) == []
    assert calls == [needed]


def test_links_refused_at_the_uac_window_are_reported(settings, monkeypatch):
    needed, _ = ar.links_of(_poland(settings), _nas(settings))
    monkeypatch.setattr(os, "symlink", _privilege_error)
    assert ar.make_links(needed, settings.state_dir, elevated=lambda links, state_dir: None) == needed


def test_another_link_error_is_raised(settings, monkeypatch):
    needed, _ = ar.links_of(_poland(settings), _nas(settings))

    def fail(*args, **kwargs):
        raise OSError("the share went away")
    monkeypatch.setattr(os, "symlink", fail)
    with pytest.raises(OSError, match="went away"):
        ar.make_links(needed, settings.state_dir, elevated=pytest.fail)


def test_the_elevated_script(settings, monkeypatch, tmp_path):
    """Windows PowerShell 5.1 reads non-ASCII paths only with the BOM; a quote in a path is doubled."""
    seen = []
    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs: seen.append(command))
    os.makedirs(settings.state_dir)
    ar._elevated([ar.Link("C:\\data\\it's", "\\\\nas\\Udost\u0119pnione\\poland", "C:\\data")], settings.state_dir)
    with open(os.path.join(settings.state_dir, "links.ps1"), "rb") as f:
        script = f.read()
    assert script.startswith(b"\xef\xbb\xbf")
    assert "cmd /c mklink /D 'C:\\data\\it''s' '\\\\nas\\Udost\u0119pnione\\poland'" in script.decode("utf-8-sig")
    assert "-Verb RunAs" in seen[0][-1] and "-Wait" in seen[0][-1]


def test_the_command_is_the_one_by_hand(settings, monkeypatch):
    """`run` reads what the window starts: the row and the target become the same Area."""
    row = _poland(settings)
    command = ar.command_of(row, _nas(settings), settings)
    assert command[0] == sys.executable and command[2] == "run"
    seen = []
    monkeypatch.setattr(ad, "supervise", lambda area, passes: seen.append((area, passes)) or 0)
    assert ad.main(command[2:]) == 0
    area, passes = seen[0]
    assert (area.name, area.area, area.source, area.resolution) == ("poland", "osm:Polska", "geoportal", 1.0)
    assert area.data_dir == _nas(settings).data_dir and area.state_dir == settings.state_dir
    assert area.min_free_gb == 200 and area.host_slots == (("opendata.geoportal.gov.pl", 2),)
    assert "--number" in passes
    assert area.queue == "" and "--queue" not in command   # no source with parts: it starts at once, as ever


def test_the_rows_of_a_source_with_parts_are_in_its_queue(settings):
    """The states, the country-wide row, the territories and an extra of `usa` wait for one another, the provinces
    for `canada`; every other row is in no queue: Finland and Åland (one source) start together as before, and so
    do British Columbia's and Ontario's own sources beside the provinces of `canada`."""
    rows = ar.rows_of(settings)

    def queue(name):
        command = ar.command_of(_row(rows, name), _nas(settings), settings)
        return command[command.index("--queue") + 1] if "--queue" in command else None
    assert "osm:Texas, United States" in ar.command_of(_row(rows, "united-states-texas"), _nas(settings), settings)
    assert {queue(name) for name in ("united-states-texas", "united-states", "puerto-rico", "u-s-virgin-islands",
                                     "utah")} == {"usa"}
    assert {queue(name) for name in ("canada-alberta-nrcan", "canada-nunavut-nrcan", "canada")} == {"canada"}
    queued = {row.source for row in rows if queue(row.name)}
    assert queued == {"usa", "canada"}
    assert queue("finland") is None and queue("aland") is None and _row(rows, "aland").source == "finland"
    assert queue("canada-british-columbia") is None and queue("canada-ontario") is None
    assert queue("united-states-alaska") is None


def test_the_memory_budget_of_a_target_and_a_row(tmp_path):
    """The row's setting over the target's; without either the command names none and `run` takes its default."""
    targets = {"cache": {"data_dir": str(tmp_path / "app")}, "NAS": {"data_dir": str(tmp_path / "x"), "max_memory_gb": 12}}
    settings = ar.load_settings(_write(tmp_path, targets=targets, rows={"austria": {"max_memory_gb": 8}}))
    rows = ar.rows_of(settings)
    austria, czechia = _row(rows, "austria"), _row(rows, "czechia")
    assert austria.max_memory_gb == 8.0 and czechia.max_memory_gb is None

    def budget(row, target):
        command = ar.command_of(row, settings.targets[target], settings)
        return command[command.index("--max-memory-gb") + 1] if "--max-memory-gb" in command else None
    assert budget(austria, "NAS") == "8" and budget(austria, "cache") == "8"
    assert budget(czechia, "NAS") == "12" and budget(czechia, "cache") is None


@pytest.mark.parametrize("contact", ["someone@example.org", "https://example.org/about", "http://example.org"])
def test_a_contact_a_provider_can_use(tmp_path, contact):
    assert ar.load_settings(_write(tmp_path, contact=contact)).contact == contact


@pytest.mark.parametrize("contact", ["someone", "someone@localhost", "example.org", "ftp://example.org", "a @b.c"])
def test_a_contact_that_is_neither_an_address_nor_a_link(tmp_path, contact):
    with pytest.raises(ar.SettingsError, match="e-mail address"):
        ar.load_settings(_write(tmp_path, contact=contact))


def test_the_contact_stays_out_of_the_command(tmp_path):
    """A command line can be read by anyone on the machine, and lands in logs."""
    settings = ar.load_settings(_write(tmp_path, contact="someone@example.org"))
    row = ar.rows_of(settings)[0]
    assert "someone@example.org" not in " ".join(ar.command_of(row, settings.targets["cache"], settings))


def test_start_detached_with_the_contact_in_its_environment(tmp_path, monkeypatch):
    settings = ar.load_settings(_write(tmp_path, contact="someone@example.org"))
    seen = {}

    class Process:
        pid = 1234

        def __init__(self, command, **kwargs):
            seen.update(kwargs, command=command)
    monkeypatch.setattr(subprocess, "Popen", Process)
    row = ar.rows_of(settings)[0]
    assert ar.start(row, settings.targets["cache"], settings) == 1234
    assert seen["env"]["FINDALINE_CONTACT"] == "someone@example.org"
    assert seen["stdin"] == subprocess.DEVNULL and seen["cwd"] == ar.REPO
    # the row's place in its queue is the time of its start: the next row started is behind it
    first = float(seen["env"][ad.QUEUE_TICKET])
    assert abs(first - time.time()) < 60
    time.sleep(0.02)
    ar.start(ar.rows_of(settings)[1], settings.targets["cache"], settings)
    assert float(seen["env"][ad.QUEUE_TICKET]) > first
    if os.name == "nt":
        assert seen["creationflags"] & subprocess.CREATE_NO_WINDOW
    else:
        assert seen["start_new_session"] is True


def test_a_started_process_outlives_who_started_it(tmp_path):
    """The window's process ends, the download goes on (a process of its own, on either system)."""
    pid_file = tmp_path / "pid.txt"
    child = "import os, sys, time; open(sys.argv[1], 'w').write(str(os.getpid())); time.sleep(30)"
    parent = ("import subprocess, sys\n"
              f"sys.path.insert(0, {os.path.join(REPO, 'tools')!r})\n"
              "import area_rows as ar\n"
              f"subprocess.Popen([sys.executable, '-c', {child!r}, {str(pid_file)!r}], stdin=subprocess.DEVNULL,\n"
              "                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **ar._detached())\n")
    subprocess.run([sys.executable, "-c", parent], check=True, timeout=60)
    deadline = time.monotonic() + 15
    while not (pid_file.exists() and pid_file.read_text()) and time.monotonic() < deadline:
        time.sleep(0.05)
    process = psutil.Process(int(pid_file.read_text()))
    try:
        assert process.is_running()
    finally:
        process.kill()


def test_stop_writes_what_the_supervisor_waits_for(settings):
    os.makedirs(settings.state_dir)
    ar.stop(["poland", "utah"], settings)
    assert os.path.exists(ad.state_file(settings.state_dir, "poland", ".stop"))
    assert os.path.exists(ad.state_file(settings.state_dir, "utah", ".stop"))


def test_the_tui_command_without_the_group(tmp_path, monkeypatch, capsys):
    """No textual: a line saying what to do, not a traceback."""
    monkeypatch.setitem(sys.modules, "area_download_tui", None)
    assert ad.main(["tui", "--settings", str(tmp_path / "none.json")]) == 2
    assert "uv sync --group tui" in capsys.readouterr().err
