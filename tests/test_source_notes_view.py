"""The source choice's note on a finished result (wave B-3: a search that switched to Alaska's radar model because a lidar
survey could not be read that day): the head's `source_notes` drawn as a note in the look of the coarser terrain's
(`SourceNotes` beside `CoarserNote`, viewer/src/result/view/ResultSummary.tsx), its text from the locale by the code,
a code the page does not know drawing nothing, a run without the key (every run saved before) drawing nothing; in the
result view on the desktop and on a phone, and on today's page. Playwright's Edge over the app's server, offline, on
the clip's run (clip_runs.view_clip) with the keys set in its store's head. Run from PowerShell
(.claude/rules/browser-tests.md)."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_shell_c import BIG, copy_clip, stub_page  # noqa: E402
from test_shell_c_view_map import DESKTOP, PHONE, WAIT, WORDS, _open, _with_boxes, view_clip  # noqa: E402,F401
from test_web import EDGE, _playwright, _server, store_with  # noqa: E402

pytestmark = pytest.mark.skipif(not os.path.exists(EDGE) or not _playwright(),
                                reason="needs Microsoft Edge and Playwright (group ui)")
NOTED = "2026-12-01_100000_Noted_00000000000000f1"  # the clip's run with a source note and coarser terrain
SENTENCE = WORDS["ui.result.lidar_survey_not_read"].replace("{{survey}}", "AK_TEST_1")
NOTES = [{"code": "lidar_survey_not_read", "params": {"survey": "AK_TEST_1"}},
         {"code": "a_code_the_page_does_not_know", "params": {"x": 1}}]
STATE = """() => [...document.querySelectorAll('.r-source-note')].map((e) => ({
  text: e.textContent.trim(), role: e.getAttribute('role'), controls: e.querySelectorAll('button, a, input, [tabindex]').length,
  icon: !!e.querySelector('svg'), next: e.nextElementSibling ? e.nextElementSibling.className : null}))"""


@pytest.fixture
def notes_site(tmp_path, view_clip):
    """A data folder with the clip's run as NOTED (its head given NOTES and the coarser terrain of
    test_shell_c_view_map's boxes) and as BIG (no key, as a run saved before), served by the app."""
    folder = tmp_path / "data"
    copy_clip(view_clip, folder, NOTED, "Clip with a source note")
    _with_boxes(folder / "runs" / NOTED)
    store_with(folder / "runs" / NOTED, head={"source_notes": NOTES})
    copy_clip(view_clip, folder, BIG, "Clip")
    page_path = stub_page(folder, "viewnotes")
    with _server(folder) as port:
        yield f"http://127.0.0.1:{port}/{page_path}?ui=c"


@pytest.mark.parametrize("context, flag", [(DESKTOP, True), (PHONE, True), (DESKTOP, False)],
                         ids=["view-desktop", "view-phone", "today"])
def test_the_source_note_on_the_result(notes_site, context, flag):
    """The known code's note with the user's sentence, once (the unknown code draws nothing), plain text with
    role="status" and the info icon, no control, right before the coarser terrain's note; the run without the key
    draws none."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            page = _open(browser, f"{notes_site}#run={NOTED}", context, flag=flag)
            page.wait_for_selector(".r-coarse", state="attached", timeout=WAIT)
            notes = page.evaluate(STATE)
            assert notes == [{"text": SENTENCE, "role": "status", "controls": 0, "icon": True,
                              "next": "r-note r-coarse"}], notes
            assert page.errors == []
            page.context.close()
            page = _open(browser, f"{notes_site}#run={BIG}", context, flag=flag)
            page.wait_for_selector(".r-summary", state="attached", timeout=WAIT)
            assert page.evaluate(STATE) == [] and page.errors == []
            page.context.close()
        finally:
            browser.close()


LONG = "AK_A_VERY_LONG_WORK_UNIT_NAME_OF_40CHARS"  # 40 characters, no space
OVERFLOW = """() => [...document.querySelectorAll('.r-source-note')].map((e) => { const s = e.querySelector('span');
  const box = e.getBoundingClientRect(), text = s.getBoundingClientRect(), icon = e.querySelector('svg').getBoundingClientRect();
  return {fits: s.scrollWidth <= s.clientWidth + 1 && text.right <= box.right + 0.5 && box.right <= e.parentElement.getBoundingClientRect().right + 0.5,
          iconFirstLine: icon.top - box.top < 16, width: Math.round(box.width), text: s.textContent}; })"""
NARROW_LIST = ("try { localStorage.setItem('findaline.layout', JSON.stringify({v: 1, list: {w: 260, open: true}, "
               "details: {w: 380, open: true}, profile: {h: 260, folded: false, l: 12, r: 12}})); } catch (e) {}")


@pytest.fixture
def long_site(tmp_path, view_clip):
    """The clip's run with a source note naming a survey of 40 characters without a space, served by the app."""
    folder = tmp_path / "data"
    copy_clip(view_clip, folder, NOTED, "Clip with a long survey's note")
    _with_boxes(folder / "runs" / NOTED)
    store_with(folder / "runs" / NOTED, head={"source_notes": [{"code": "lidar_survey_not_read",
                                                                 "params": {"survey": LONG}}]})
    page_path = stub_page(folder, "viewlong")
    with _server(folder) as port:
        yield f"http://127.0.0.1:{port}/{page_path}?ui=c"


@pytest.mark.parametrize("device", ["desktop-narrowest-list", "iphone", "pixel"])
def test_a_long_survey_name_wraps_inside_the_note(long_site, device):
    """The design review's findings 2 and 3: the note's icon on its first line (the coarser note's layout) and a survey
    name of 40 characters without a space wrapping inside the note, on the desktop with the list column at its
    narrowest (260 px, LIMITS.list) and on both phones (Playwright's iPhone 13 on WebKit, Pixel 7 on Edge)."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        if device == "iphone":
            browser, context = p.webkit.launch(headless=True), dict(p.devices["iPhone 13"])
        else:
            browser = p.chromium.launch(channel="msedge", headless=True)
            context = dict(p.devices["Pixel 7"]) if device == "pixel" else dict(DESKTOP)
        context.pop("default_browser_type", None)
        try:
            page = _open(browser, f"{long_site}#run={NOTED}", context,
                         script=NARROW_LIST if device.startswith("desktop") else "")
            page.wait_for_selector(".r-source-note", state="attached", timeout=WAIT)
            notes = page.evaluate(OVERFLOW)
            assert len(notes) == 1 and notes[0]["fits"] and notes[0]["iconFirstLine"] and LONG in notes[0]["text"], notes
            if device.startswith("desktop"):
                assert page.evaluate("() => Math.round(document.querySelector('.c-col-list').getBoundingClientRect().width)") \
                    <= 262, "the list column at its narrowest"
            assert [e for e in page.errors if "ResizeObserver loop" not in e] == []
            page.context.close()
        finally:
            browser.close()


KEPT = "2026-12-01_140000_Kept_00000000000000f6"  # the clip's run as one kept on its cached lidar (fix round 2)
KEPT_SENTENCE = WORDS["ui.result.lidar_survey_not_read_cached"].replace("{{survey}}", "AK_TEST_1")


@pytest.fixture
def kept_site(tmp_path, view_clip):
    """The clip's run with the kept case's note (lidar_survey_not_read_cached) and the coarser terrain, served."""
    folder = tmp_path / "data"
    copy_clip(view_clip, folder, KEPT, "Clip kept on its cached lidar")
    _with_boxes(folder / "runs" / KEPT)
    store_with(folder / "runs" / KEPT, head={"source_notes": [{"code": "lidar_survey_not_read_cached",
                                                                "params": {"survey": "AK_TEST_1"}}]})
    page_path = stub_page(folder, "viewkept")
    with _server(folder) as port:
        yield f"http://127.0.0.1:{port}/{page_path}?ui=c"


@pytest.mark.parametrize("context, flag", [(DESKTOP, True), (PHONE, True), (DESKTOP, False)],
                         ids=["view-desktop", "view-phone", "today"])
def test_the_kept_cases_note_on_the_result(kept_site, context, flag):
    """The kept case's note (the user's answer 3 of 2026-12-02) with its sentence word for word, in the same place and
    look as the switched case's (right before the coarser terrain's note, plain text, role="status")."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        try:
            page = _open(browser, f"{kept_site}#run={KEPT}", context, flag=flag)
            page.wait_for_selector(".r-coarse", state="attached", timeout=WAIT)
            assert page.evaluate(STATE) == [{"text": KEPT_SENTENCE, "role": "status", "controls": 0, "icon": True,
                                             "next": "r-note r-coarse"}]
            assert page.errors == []
            page.context.close()
        finally:
            browser.close()
