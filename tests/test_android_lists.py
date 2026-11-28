"""tools/android_lists.py offline (the emulator itself is run by hand): the screen's pixel under a point of the page,
the screen's size from `adb shell wm size`, NameBox's rule for the form's scroll at its edges, what a field's report
fails on, the options, and a clear stop without the SDK."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))

import android_lists as al  # noqa: E402


def test_device_point():
    """A point of the page in CSS px, the page's top on the screen in CSS px, the device's pixel ratio (a Pixel 7:
    2.625, Chrome's toolbar and the status bar 107.8 px): the screen's pixel, rounded."""
    assert al.device_point(206.1, 643.66, 107.8, 2.625) == (541, 1973)
    assert al.device_point(0, 0, 0, 3) == (0, 0)


def test_screen_size():
    assert al.screen_size("Physical size: 1080x2400\n") == (1080, 2400)
    assert al.screen_size("Physical size: 1080x2400\r\nOverride size: 720x1600\r\n") == (720, 1600)


@pytest.mark.parametrize("c, ok", [
    ({"rowTop": 178.4, "room": -0.33}, True),       # the list's foot 8 px above the keyboard (Android, "Krakow")
    ({"rowTop": 22.9, "room": 1.5}, True),
    ({"rowTop": 0.4, "room": -40.0}, True),         # the field at the top, the list cut
    ({"rowTop": -1.5, "room": 0.0}, False),          # the field's top out of sight
    ({"rowTop": 30.0, "room": 12.0}, False),         # scrolled too little: room left under the list
    ({"rowTop": 30.0, "room": -12.0}, False),        # the list cut while the field could still go up
])
def test_follows_rule(c, ok):
    assert al.follows_rule(c) is ok


def _report(keyboard=True, **sight):
    return {"keyboard": keyboard, "sight": {"position": "static", "under": 8.0, "rowTop": 20.0, "room": 0.0, **sight}}


def test_failures():
    assert al.failures(_report()) == []
    assert al.failures(_report(keyboard=False)) == ["the keyboard was not up"]
    assert "not under its field" in al.failures(_report(position="fixed"))[0]
    assert "not under its field" in al.failures(_report(under=-4.0))[0]
    assert "breaks the rule" in al.failures(_report(room=10.0))[0]


def test_options_and_no_sdk(monkeypatch, tmp_path, capsys):
    with pytest.raises(SystemExit):
        al.main(["--fields", "place,nowhere"])
    assert "--fields takes place, osm, within" in capsys.readouterr().err
    monkeypatch.setenv("ANDROID_HOME", str(tmp_path))
    with pytest.raises(SystemExit, match="no adb at"):
        al.main(["--fields", "place"])
