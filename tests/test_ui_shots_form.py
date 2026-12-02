"""tools/ui_shots.py's states of the search form's bar with warnings and cost facts (the form's warnings, 2026-12-02):
the pure parts. The pictures are taken by hand (.claude/rules/viewer.md)."""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))
import ui_shots  # noqa: E402


def test_the_forms_states():
    """The seven states are pages of the search family with an estimate answered in the page: none, two and four
    warnings, the phones' unfolded bar of each, the desktop's opened list; the two-warning state is the limited
    user's. Each answer is /api/estimate's as jobs.quick_estimate gives it (its keys, the notes with their codes and
    the catalogue's sentences) plus `reasons`, which only a server of before sent; no other request is answered."""
    import messages
    names = ["c-form-none", "c-form-none-open", "c-form-two", "c-form-two-open", "c-form-four", "c-form-four-open",
             "c-form-four-more"]
    assert list(ui_shots.FORM_PAGES) == names and set(names) <= set(ui_shots.PAGES)
    assert set(ui_shots.select_pages("c-form-")) == set(names)
    assert {ui_shots.page_family(n) for n in names} == {"search"}
    for name in names:
        ui, hash_, steps, user = ui_shots.PAGES[name]
        assert (ui, hash_) == ("c", "#new") and steps[:2] == [ui_shots.POINT, ui_shots.READY], name
        assert steps[2:] == ([".s-sum"] if name.endswith("-open") else [".s-warn-more"] if name.endswith("-more") else [])
        assert user == ("walker" if "-two" in name else "admin"), name
        script = ui_shots.page_storage(name)
        assert "'/api/estimate'" in script and "f(url, init)" in script, name
    counts = {state: len(answer["messages"]) for state, answer in ui_shots.FORM_ESTIMATES.items()}
    assert counts == {"none": 0, "two": 2, "four": 4}
    for answer in ui_shots.FORM_ESTIMATES.values():
        assert set(answer) == {"messages", "reasons", "download_mb", "at_least", "work_gb", "disk_over", "source", "tiles",
                               "resolution", "km2", "area"}
        assert answer["disk_over"] == (answer["work_gb"] > 4) and answer["download_mb"] == 310
        for kind, text, info in answer["messages"]:
            assert kind == "warning" and text == messages.text(f"error.{info['code']}", **info["params"])
            assert "{{" not in text and "error." not in text, text
    four = ui_shots.FORM_ESTIMATES["four"]
    assert four["at_least"] and four["disk_over"] and len(ui_shots.FORM_SURVEY_LONG) == 40
    assert ui_shots.FORM_SURVEY_LONG in four["messages"][0][1] and " " not in ui_shots.FORM_SURVEY_LONG
    assert not ui_shots.FORM_ESTIMATES["two"]["at_least"] and not ui_shots.FORM_ESTIMATES["two"]["disk_over"]
