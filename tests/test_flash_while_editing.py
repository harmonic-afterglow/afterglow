"""A flash that finishes while a device's editor is open retires the device's one-time
"new" flag; saving the editor afterwards does not bring it back (#31)."""
from __future__ import annotations

import copy

import pytest


@pytest.fixture
def tab(qapp_or_skip):
    from afterglow.gui.tabs import DevicesTab
    project = {"devices": [{"id": "tv", "label": "TV", "commands": [], "signals": {},
                            "properties": {"IsNewDevice": "true", "Other": "x"}}],
               "activities": [], "settings": {"remote": "harmony-900"}}
    widget = DevicesTab(project, [])
    yield widget
    widget.deleteLater()


def test_saving_an_editor_after_the_flash_keeps_the_flag_retired(tab, monkeypatch):
    from afterglow.gui import tabs
    from afterglow.gui.project import retire_new_devices

    class Editor:
        def __init__(self, _templates, _parent, existing, **_kwargs):
            self.result_spec = copy.deepcopy(existing)        # opened before the flash

        def exec(self):
            retire_new_devices(tab.project, ["tv"])          # the flash finishes
            self.result_spec["label"] = "Television"          # the edit
            return True

        def deleteLater(self):
            pass

        def removed_commands(self):
            return []

        def renames(self):
            return {}

        def removed_inputs(self):
            return []

        def input_renames(self):
            return {}

        def rf_token(self):
            return None
    monkeypatch.setattr(tabs, "DeviceEditor", Editor)
    tab.edit_device(0)
    [device] = tab.project["devices"]
    assert device["label"] == "Television"
    assert device["properties"] == {"Other": "x"}
