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
