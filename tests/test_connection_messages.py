"""Setting up the connection - Windows' driver, the USB network link, device sources -
says what happened and what to do in the person's words (docs/error-messages.md):
no exception class names, no arrows, the technical detail in the log."""
from __future__ import annotations

from pathlib import Path

import pytest

from afterglow import hao, windows_driver

SOURCE = Path(windows_driver.__file__).parent


def test_permission_refused_is_the_person_s_to_give():
    class Ctypes:
        @staticmethod
        def get_last_error():
            return 5
    said = str(windows_driver._failed("switch the remote", Ctypes))
    assert said.startswith("Windows refused permission") and "error 5" not in said


def test_any_other_windows_code_asks_for_a_report():
    class Ctypes:
        @staticmethod
        def get_last_error():
            return 1234
    said = str(windows_driver._failed("switch the remote", Ctypes))
    assert "Help > Save a Problem Report" in said


def test_the_usb_link_not_answering_says_so_without_an_address():
    with pytest.raises(hao.NotReachable) as raised:
        hao.Channel(host="127.0.0.1", port=1, timeout=0.2)
    said = str(raised.value)
    assert said.startswith("The remote did not answer over its USB network link")
    assert "127.0.0.1" not in said and "Errno" not in said


@pytest.mark.parametrize("name", ["gui/app.py", "gui/usb_driver.py", "hao.py", "usb_link.py",
                                  "gui/device_wizard.py"])
def test_no_arrow_or_curly_quote_in_what_these_modules_say(name):
    text = (SOURCE / name).read_text(encoding="utf-8")
    for glyph in ("\\u2192", "\\u2018", "\\u2019"):
        assert glyph not in text, (name, glyph)


def test_the_driver_switch_never_shows_an_exception_class():
    text = (SOURCE / "gui" / "usb_driver.py").read_text(encoding="utf-8")
    assert "type(exc).__name__" not in text
