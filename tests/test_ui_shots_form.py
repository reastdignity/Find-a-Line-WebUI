"""tools/ui_shots.py's states of the search form's bar with warnings and cost facts (the form's warnings, 2026-12-02
and its fix round of 2026-12-03): the pure parts. The pictures are taken by hand (.claude/rules/viewer.md)."""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))
import ui_shots  # noqa: E402

# name -> (the steps after the centre's click and the estimate, the user, the steps before them)
STATES = {
    "c-form-none": ([], "admin", []), "c-form-none-open": ([".s-sum"], "admin", []),
    "c-form-two": ([], "walker", []), "c-form-two-open": ([".s-sum"], "walker", []),
    "c-form-four": ([], "admin", []), "c-form-four-open": ([".s-sum"], "admin", []),
    "c-form-local": ([], "admin", []), "c-form-local-open": ([".s-sum"], "admin", []),
    "c-form-four-more": ([".s-warn-more"], "admin", []),
    "c-form-four-open-more": ([".s-sum", ".s-warn-more"], "admin", []),
    "c-form-four-open-focus": ([".s-sum", ".s-warn-more"] + ui_shots.FORM_FOCUS, "admin", []),
    "c-form-four-open-refused": ([".s-sum", ".s-warn-more"] + ui_shots.FORM_REFUSED, "admin", []),
    "c-form-four-small": ([], "admin", ui_shots.FORM_SMALL),
    "c-form-four-small-open": ([".s-sum"], "admin", ui_shots.FORM_SMALL),
    "c-form-two-side-open": ([".s-sum"], "walker", ui_shots.FORM_SIDE),
    "c-form-two-side-refused": ([".s-sum"] + ui_shots.FORM_REFUSED, "walker", ui_shots.FORM_SIDE),
}


def test_the_forms_states():
    """The states are pages of the search family with an estimate answered in the page: none, two and four warnings
    and a local app's answer, the phones' unfolded bar of each, the list's link pressed (a desktop; a phone's unfolded
    bar), the keyboard's focus on the link in a phone's box (from the summary row), a refused start, a phone of 360 x
    640 and one held sideways; the
    two-warning states are the limited user's. Each answer is /api/estimate's as jobs.quick_estimate gives it (its
    keys, the notes with their codes and the catalogue's sentences), with `reasons` as a server of before filled it;
    only a "-refused" page answers a start (409, nothing queued); no other request is answered in the page."""
    import messages
    assert list(ui_shots.FORM_PAGES) == list(STATES) and set(STATES) <= set(ui_shots.PAGES)
    assert set(ui_shots.select_pages("c-form-")) == set(STATES)
    assert {ui_shots.page_family(n) for n in STATES} == {"search"}
    for name, (after, who, before) in STATES.items():
        ui, hash_, steps, user = ui_shots.PAGES[name]
        assert (ui, hash_, user) == ("c", "#new", who), name
        assert steps == before + [ui_shots.POINT, ui_shots.READY] + after, name
        script = ui_shots.page_storage(name)
        assert "'/api/estimate'" in script and "f(url, init)" in script, name
        assert ("status: 409" in script and '"queue_full"' in script and "full = {" in script) == name.endswith("-refused"), name
        assert ("full = null" in script) != name.endswith("-refused"), name
    assert ui_shots.FORM_SMALL[0] == "sideways:360x640" and ui_shots.FORM_SIDE[0] == "sideways:667x375"
    assert ui_shots.FORM_FOCUS == ["js:document.querySelector('.s-bar .s-sum:not(.s-count)').focus()", "key:Shift+Tab"]
    counts = {state: len(answer["messages"]) for state, answer in ui_shots.FORM_ESTIMATES.items()}
    assert counts == {"none": 0, "two": 2, "four": 4, "local": 0}
    for answer in ui_shots.FORM_ESTIMATES.values():
        assert set(answer) == {"messages", "reasons", "download_mb", "at_least", "work_gb", "disk_shown", "source", "tiles",
                               "resolution", "km2", "area"}
        assert answer["download_mb"] == 310
        for kind, text, info in answer["messages"]:
            assert kind == "warning" and text == messages.text(f"error.{info['code']}", **info["params"])
            assert "{{" not in text and "error." not in text, text
    four, local = ui_shots.FORM_ESTIMATES["four"], ui_shots.FORM_ESTIMATES["local"]
    # the working disk over the bound: no fact on the tool's public site, the fact in a local app's answer
    assert four["work_gb"] == local["work_gb"] == 6.2 and four["disk_shown"] is False and local["disk_shown"] is True
    assert ui_shots.form_estimate(0, work_gb=3.9, public=False)["disk_shown"] is False
    assert four["at_least"] and len(ui_shots.FORM_SURVEY_LONG) == 40
    assert ui_shots.FORM_SURVEY_LONG in four["messages"][0][1] and " " not in ui_shots.FORM_SURVEY_LONG
    assert not ui_shots.FORM_ESTIMATES["two"]["at_least"] and not ui_shots.FORM_ESTIMATES["two"]["disk_shown"]
