"""Keeping a HID remote awake on Windows: everything around the Windows calls.

The registry value and the device restart were proven by hand against a Harmony 688 on
Windows 10. Here the registry, the device list, the restart and the elevation are
stand-ins, and what is pinned is which device is touched, what is written, what is put
back, and when the user is asked.
"""
import json

import pytest

from afterglow import remotes as remote_profiles
from afterglow import windows_awake, windows_driver

A_688 = r"USB\VID_0400&PID_C359\5&1487BDB9&0&2"
SAME_REMOTE_OTHER_PORT = r"USB\VID_0400&PID_C359\5&1487BDB9&0&3"
A_900 = r"USB\VID_046D&PID_C11F\5&1487BDB9&0&4"
A_MOUSE = r"USB\VID_046D&PID_C52B\5&1487BDB9&0&5"


class Windows:
    """A PC: the devices plugged in and each one's own registry key."""

    def __init__(self, monkeypatch, plugged, values=None):
        self.plugged = list(plugged)
        self.keys = {instance: {} for instance in plugged}
        for instance, held in (values or {}).items():
            self.keys[instance].update(held)
        self.restarted = []
        monkeypatch.setattr(windows_awake.sys, "platform", "win32")
        monkeypatch.setattr(windows_awake, "_present", self.present)
        monkeypatch.setattr(windows_awake, "_read", self.read)
        monkeypatch.setattr(windows_awake, "_write", self.write)
        monkeypatch.setattr(windows_awake, "_restart", self.restarted.append)

    def present(self, idents):
        return [instance for instance in self.plugged
                if instance.upper().split("\\")[1] in idents]

    def read(self, instance, name):
        return self.keys[instance].get(name)

    def write(self, instance, name, value):
        if value is None:
            self.keys[instance].pop(name, None)
        else:
            self.keys[instance][name] = value


def test_the_remotes_come_from_the_data_not_from_the_code():
    ids = windows_awake.hardware_ids()
    assert "VID_0400&PID_C359" in ids, "the 688 it was measured on"
    assert all(ident.startswith("VID_") and "&PID_" in ident for ident in ids)
    assert "VID_046D&PID_C11F" not in ids, "the 900 is not a HID remote"


def test_a_profile_can_say_it_for_its_own_remote(tmp_path):
    source = remote_profiles.LIBRARY / "harmony-650" / "profile.json"
    profile = json.loads(source.read_text(encoding="utf-8"))
    profile["usb"] = {"windows_keep_awake": ["046d:c1ff"]}
    folder = tmp_path / "harmony-650"
    folder.mkdir()
    (folder / "profile.json").write_text(json.dumps(profile), encoding="utf-8")
    assert windows_awake.hardware_ids(tmp_path) == ("VID_046D&PID_C1FF",)


def test_an_id_that_is_not_a_usb_id_is_refused_not_guessed(tmp_path):
    (tmp_path / "models.json").write_text(json.dumps(
        {"models": {"1": {"model": "x", "windows_keep_awake": ["C359"]}}}))
    with pytest.raises(ValueError):
        windows_awake.hardware_ids(tmp_path)


def test_only_the_usb_device_itself_counts_as_the_remote():
    idents = ("VID_0400&PID_C359",)
    assert windows_awake._is_remote(A_688, idents)
    assert windows_awake._is_remote(A_688.lower(), idents), "Windows varies the case"
    assert windows_awake._is_remote(A_688, ("vid_0400&pid_c359",))
    assert not windows_awake._is_remote(
        r"USB\VID_0400&PID_C359&MI_00\6&22FA0D51&0&0000", idents), "an interface of it"
    assert not windows_awake._is_remote(
        r"HID\VID_0400&PID_C359\6&22FA0D51&0&0000", idents), "the HID device under it"
    assert not windows_awake._is_remote(r"USB\VID_0400&PID_C35A\5&1487BDB9&0&2", idents)
    assert not windows_awake._is_remote(A_900, idents)
    assert not windows_awake._is_remote(r"USB\VID_0400&PID_C359", idents)
    assert not windows_awake._is_remote(A_688, ())


def test_a_restart_that_fails_says_the_setting_waits_for_the_next_replug(monkeypatch):
    pc = Windows(monkeypatch, [A_688], {A_688: {windows_awake.VALUE: 1}})

    def refuse(instance):
        raise windows_awake.AwakeError("Windows could not restart the remote (error 5).")
    monkeypatch.setattr(windows_awake, "_restart", refuse)
    said = windows_awake.apply(windows_awake.KEEP_AWAKE)
    assert pc.keys[A_688][windows_awake.VALUE] == 0, "the write stands"
    assert said == ("The setting is saved, but Windows could not restart the remote. It "
                    "takes effect the next time the remote is unplugged and plugged back in.")


def test_two_remotes_are_both_changed_and_spoken_of_as_two(monkeypatch):
    pc = Windows(monkeypatch, [A_688, SAME_REMOTE_OTHER_PORT])
    said = windows_awake.apply(windows_awake.KEEP_AWAKE)
    assert pc.restarted == [A_688, SAME_REMOTE_OTHER_PORT]
    assert said == "Windows now leaves the remotes awake while they are plugged in."


def test_nothing_is_looked_for_off_windows(monkeypatch):
    monkeypatch.setattr(windows_awake.sys, "platform", "linux")
    monkeypatch.setattr(windows_awake, "_present",
                        lambda idents: pytest.fail("looked at the devices"))
    assert not windows_awake.applicable()
    assert windows_awake.remotes() == []
    assert not windows_awake.needs_step()
    with pytest.raises(windows_awake.AwakeError):
        windows_awake.apply(windows_awake.KEEP_AWAKE)


def test_only_a_remote_windows_may_still_suspend_needs_the_step(monkeypatch):
    pc = Windows(monkeypatch, [A_688, A_900, A_MOUSE])
    assert windows_awake.remotes() == [{"id": A_688, "awake": False}]
    assert windows_awake.needs_step()
    pc.keys[A_688][windows_awake.VALUE] = 1
    assert windows_awake.needs_step()
    pc.keys[A_688][windows_awake.VALUE] = 0
    assert windows_awake.remotes() == [{"id": A_688, "awake": True}]
    assert not windows_awake.needs_step()
    assert not windows_awake.needs_step([])


def test_keeping_awake_writes_one_value_of_the_one_remote(monkeypatch):
    pc = Windows(monkeypatch, [A_688, A_900, A_MOUSE],
                 {A_688: {windows_awake.VALUE: 1, "SelectiveSuspendEnabled": b"\0"}})
    said = windows_awake.apply(windows_awake.KEEP_AWAKE)
    assert pc.keys[A_688] == {windows_awake.VALUE: 0, windows_awake.PREVIOUS: "1",
                              "SelectiveSuspendEnabled": b"\0"}
    assert pc.keys[A_900] == {} and pc.keys[A_MOUSE] == {}, "no other device is touched"
    assert pc.restarted == [A_688], "Windows reads the value when the device starts"
    assert said == "Windows now leaves the remote awake while it is plugged in."


def test_restoring_puts_back_exactly_what_was_there(monkeypatch):
    pc = Windows(monkeypatch, [A_688], {A_688: {windows_awake.VALUE: 1}})
    windows_awake.apply(windows_awake.KEEP_AWAKE)
    said = windows_awake.apply(windows_awake.ALLOW_SLEEP)
    assert pc.keys[A_688] == {windows_awake.VALUE: 1}
    assert pc.restarted == [A_688, A_688]
    assert said == "Windows may put the remote to sleep again."


def test_a_remote_that_had_no_value_has_none_again_after_restoring(monkeypatch):
    pc = Windows(monkeypatch, [A_688])
    windows_awake.apply(windows_awake.KEEP_AWAKE)
    assert pc.keys[A_688] == {windows_awake.VALUE: 0,
                              windows_awake.PREVIOUS: windows_awake.ABSENT}
    windows_awake.apply(windows_awake.ALLOW_SLEEP)
    assert pc.keys[A_688] == {}


def test_asking_twice_does_not_forget_what_the_value_was(monkeypatch):
    pc = Windows(monkeypatch, [A_688], {A_688: {windows_awake.VALUE: 1}})
    windows_awake.apply(windows_awake.KEEP_AWAKE)
    assert windows_awake.apply(windows_awake.KEEP_AWAKE) == "Nothing needed changing."
    assert pc.restarted == [A_688], "a remote already awake is not restarted"
    assert pc.keys[A_688][windows_awake.PREVIOUS] == "1"


def test_a_value_set_by_hand_goes_back_to_windows_default(monkeypatch):
    pc = Windows(monkeypatch, [A_688], {A_688: {windows_awake.VALUE: 0}})
    windows_awake.apply(windows_awake.ALLOW_SLEEP)
    assert pc.keys[A_688] == {windows_awake.VALUE: 1}


def test_restoring_leaves_a_remote_that_was_never_changed_alone(monkeypatch):
    pc = Windows(monkeypatch, [A_688], {A_688: {windows_awake.VALUE: 1}})
    assert windows_awake.apply(windows_awake.ALLOW_SLEEP) == "Nothing needed changing."
    assert pc.restarted == [] and pc.keys[A_688] == {windows_awake.VALUE: 1}


def test_another_usb_port_is_another_device(monkeypatch):
    pc = Windows(monkeypatch, [A_688], {A_688: {windows_awake.VALUE: 1}})
    windows_awake.apply(windows_awake.KEEP_AWAKE)
    pc.plugged = [SAME_REMOTE_OTHER_PORT]
    pc.keys[SAME_REMOTE_OTHER_PORT] = {}
    assert windows_awake.needs_step(), "the remote on its new port is asked about again"
    assert pc.keys[A_688][windows_awake.VALUE] == 0


def test_with_no_such_remote_plugged_in_it_says_so(monkeypatch):
    Windows(monkeypatch, [A_900, A_MOUSE])
    assert (windows_awake.apply(windows_awake.KEEP_AWAKE)
            == "No remote that Windows puts to sleep is plugged in.")


def test_the_elevated_half_takes_both_changes_through_the_drivers_door(tmp_path,
                                                                        monkeypatch):
    result = tmp_path / "result.json"
    monkeypatch.setattr(windows_awake, "apply", lambda action: f"did {action}")
    for action in windows_awake.ACTIONS:
        assert windows_driver.main(["--usb-driver", action, "--result", str(result)]) == 0
        assert json.loads(result.read_text()) == {"ok": True, "message": f"did {action}"}

    def refuse(action):
        raise windows_awake.AwakeError("Windows could not restart the remote (error 5).")
    monkeypatch.setattr(windows_awake, "apply", refuse)
    assert windows_driver.main(["--usb-driver", "keep-awake", "--result", str(result)]) == 1
    assert json.loads(result.read_text())["message"].startswith("Windows could not")


# --- the offer ---------------------------------------------------------------------------

class Box:
    """A message box that records what it was asked and answers as told."""
    asked: list = []
    answer = "Not now"
    tick_never = False
    Icon = type("Icon", (), {"Question": 0})
    ButtonRole = type("ButtonRole", (), {"AcceptRole": 0, "RejectRole": 1})
    told: list = []

    def __init__(self, *_):
        self.buttons, self.check = [], None
        Box.asked.append(self)

    def setIcon(self, _): pass
    def setWindowTitle(self, title): self.title = title
    def setText(self, text): self.text = text
    def setInformativeText(self, text): self.informative = text

    def addButton(self, label, _role):
        self.buttons.append(label)
        return label

    def setCheckBox(self, box):
        self.check = box
        box.setChecked(Box.tick_never)

    def exec(self): pass
    def clickedButton(self):
        return next(button for button in self.buttons if button == Box.answer)

    @staticmethod
    def information(_parent, _title, text): Box.told.append(text)

    @staticmethod
    def warning(_parent, _title, text): Box.told.append(text)


@pytest.fixture
def offer(monkeypatch, qapp_or_skip, tmp_path):
    from afterglow.gui import usb_driver
    from afterglow.qt.QtCore import QSettings
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    store = {}

    class Settings:
        def __init__(self, *_): pass
        def value(self, key, default=None, type=None): return store.get(key, default)
        def setValue(self, key, value): store[key] = value
        def sync(self): pass

    Box.asked, Box.told, Box.answer, Box.tick_never = [], [], "Not now", False
    monkeypatch.setattr(usb_driver, "_not_now", [])
    monkeypatch.setattr(usb_driver, "QSettings", Settings)
    monkeypatch.setattr(usb_driver, "QMessageBox", Box)
    monkeypatch.setattr(usb_driver, "_relevant", lambda: False)      # no 900 offer here
    monkeypatch.setattr(windows_awake.sys, "platform", "win32")
    switched = []
    monkeypatch.setattr(usb_driver, "_switch",
                        lambda parent, action, owner=None: switched.append(action)
                        or (True, "done"))
    usb_driver.switched, usb_driver.store = switched, store
    return usb_driver


def test_the_offer_is_made_only_for_a_remote_windows_may_suspend(offer, monkeypatch):
    monkeypatch.setattr(offer, "_sleepers", lambda: [])
    offer.offer_before_operation(None)                 # no such remote plugged in
    monkeypatch.setattr(offer, "_sleepers", lambda: [{"id": A_688, "awake": True}])
    offer.offer_before_operation(None)                 # already kept awake
    assert Box.asked == []
    monkeypatch.setattr(offer, "_sleepers", lambda: [{"id": A_688, "awake": False}])
    offer.offer_before_operation(None)
    assert [box.title for box in Box.asked] == ["Keep the remote awake?"]


def test_nothing_is_offered_or_asked_off_windows(offer, monkeypatch):
    monkeypatch.setattr(windows_awake.sys, "platform", "linux")
    monkeypatch.setattr(offer, "_sleepers", lambda: pytest.fail("looked for remotes"))
    offer.offer_before_operation(None)
    assert Box.asked == [] and offer.switched == []


def test_nothing_is_changed_unless_the_user_says_so(offer, monkeypatch):
    monkeypatch.setattr(offer, "_sleepers", lambda: [{"id": A_688, "awake": False}])
    offer.offer_before_operation(None)                 # answers "Not now"
    assert offer.switched == [], "never applied silently"
    offer.offer_before_operation(None)
    assert len(Box.asked) == 1, "'Not now' holds until Afterglow is closed"
    offer._not_now.clear()                             # the next start
    Box.answer = "Keep it awake"
    offer.offer_before_operation(None)
    assert offer.switched == [windows_awake.KEEP_AWAKE]


def test_two_remotes_are_asked_about_as_two(offer, monkeypatch):
    monkeypatch.setattr(offer, "_sleepers", lambda: [
        {"id": A_688, "awake": False}, {"id": SAME_REMOTE_OTHER_PORT, "awake": False}])
    offer.offer_before_operation(None)
    box = Box.asked[0]
    assert box.title == "Keep the remotes awake?" and "these remotes" in box.text
    assert box.buttons == ["Keep them awake", "Not now"]


def test_dont_ask_again_is_remembered_and_is_its_own_answer(offer, monkeypatch):
    from afterglow.gui.constants import KEEP_AWAKE_ASK_KEY, USB_DRIVER_ASK_KEY
    monkeypatch.setattr(offer, "_sleepers", lambda: [{"id": A_688, "awake": False}])
    Box.tick_never = True
    offer.offer_before_operation(None)
    assert offer.store == {KEEP_AWAKE_ASK_KEY: True}
    assert USB_DRIVER_ASK_KEY not in offer.store, "not the direct-access answer"
    offer.offer_before_operation(None)
    assert len(Box.asked) == 1, "not asked a second time"


def test_the_offer_is_plain_ascii_and_says_what_it_changes_and_how_to_undo_it(
        offer, monkeypatch):
    monkeypatch.setattr(offer, "_sleepers", lambda: [{"id": A_688, "awake": False}])
    offer.offer_before_operation(None)
    box = Box.asked[0]
    everything = " ".join([box.title, box.text, box.informative, *box.buttons])
    assert everything.isascii()
    assert "one power setting of this remote on this USB port" in everything
    assert "Nothing else on the PC changes." in everything
    assert "administrator permission" in everything
    assert "Settings > Remote connection puts it back." in everything
    assert "asks you to replug the remote" in everything, "the fallback is named"
    assert box.buttons == ["Keep it awake", "Not now"]


def test_a_declined_permission_changes_nothing_and_the_operation_goes_on(
        monkeypatch, qapp_or_skip):
    from afterglow.gui import usb_driver
    Box.told = []
    monkeypatch.setattr(usb_driver, "QMessageBox", Box)
    monkeypatch.setattr(windows_driver, "run_elevated",
                        lambda action: (False, windows_driver.CANCELLED))
    ok, message = usb_driver._switch(None, windows_awake.KEEP_AWAKE)
    assert not ok and message == windows_driver.CANCELLED
    assert Box.told == ["Nothing was changed: Windows did not get permission."]
