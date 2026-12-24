"""Sentences whose filler once made them read wrong when nothing was known to fill in."""
from afterglow import problems, windows_driver


def test_a_remote_without_a_name_is_not_the_this_remote():
    text = problems.say("unsupported.read_unknown")
    assert text.startswith("Afterglow does not support this remote yet")


def test_a_driver_change_on_a_remote_that_went_away_says_so(monkeypatch):
    monkeypatch.setattr(windows_driver, "_settle", lambda want_winusb: [])
    text = windows_driver._changed(windows_driver.INSTALL)
    assert text.startswith("The remote is not plugged in")
