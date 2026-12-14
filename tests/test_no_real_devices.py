"""No test sees the USB devices of the machine it runs on (conftest._no_real_usb_devices).

On a Windows PC with a sleeping HID remote plugged in, a test that reached an operation's
offers found the remote and opened the real keep-awake question, which nobody answers
offscreen, and the run never ended. These take the Windows paths on any system and check
that nothing is found and nothing is asked.
"""
from __future__ import annotations

import pytest


def test_the_listings_find_nothing_plugged_in(monkeypatch):
    from afterglow import windows_awake, windows_driver
    monkeypatch.setattr(windows_driver, "applicable", lambda: True)
    monkeypatch.setattr(windows_awake, "applicable", lambda: True)
    assert windows_driver.remotes() == []
    assert windows_awake.remotes() == []
    assert not windows_awake.needs_step()


def test_anything_else_reaching_windows_device_api_fails(monkeypatch):
    from afterglow import windows_awake, windows_driver
    from conftest import RealDevicesInATest
    monkeypatch.setattr(windows_driver, "applicable", lambda: True)
    with pytest.raises(RealDevicesInATest):
        windows_driver._api().setupapi
    with pytest.raises(RealDevicesInATest):
        windows_awake._restart("USB\\VID_046D&PID_C129\\5&1")


def test_an_operation_s_offers_ask_nothing(monkeypatch, qapp_or_skip):
    from afterglow import windows_awake, windows_driver
    from afterglow.gui import usb_driver
    monkeypatch.setattr(windows_driver, "applicable", lambda: True)
    monkeypatch.setattr(windows_awake, "applicable", lambda: True)
    monkeypatch.setattr(usb_driver, "_relevant", lambda: True)
    monkeypatch.setattr(usb_driver, "QMessageBox",
                        lambda *a, **k: pytest.fail("a real offer was opened"))
    usb_driver.offer_before_operation(None)
