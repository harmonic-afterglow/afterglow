"""Two commands on one key: no remote's build picks one of them, it refuses, so the
Commands page says so - for every key a command is on, not its first alone - in the
warning and on the remote's picture alike."""
from __future__ import annotations

import pytest

from afterglow import ir_signal, project_devices, remotes

ROWS = [["Alpha", "", "", "", "Menu"], ["Zeta", "", "", "", ["Exit", "Menu"]],
        ["Other", "", "", "", "VolumeMute"]]


def _device(rows=ROWS, **more):
    return {"schema": project_devices.SCHEMA, "id": "40009001", "label": "TV",
            "type": "Television", "mfr": "A", "model": "M",
            "commands": [list(row) for row in rows],
            "signals": {row[0]: ir_signal.protocol_signal(
                "nec1", {"address": 1, "command": at}, name=row[0])
                for at, row in enumerate(rows)}, **more}


def _page(device, remote="harmony-900"):
    from afterglow.gui.device_commands import CommandsPage
    return CommandsPage(device, remote=remotes.get(remote))


def _buildable():
    return sorted(profile.id for profile in remotes.load_all()
                  if profile.status != "read-only")


@pytest.mark.parametrize("remote", _buildable())
def test_no_remote_is_built_with_two_commands_on_one_key(remote, tmp_path):
    from conftest import ROOT
    from afterglow.build_service import ConfigBuildService
    from afterglow.problems import Problem
    keys = remotes.get(remote).hard_keys[:2]
    for rows in (["Zeta", "", "", "", keys[0]], ["Alpha", "", "", "", keys[::-1]]), \
            (["Alpha", "", "", "", keys[0]], ["Zeta", "", "", "", keys[::-1]]):
        out = tmp_path / "out.ezhex"
        with pytest.raises(Problem, match=f"both '{rows[0][0]}' and '{rows[1][0]}' use the"):
            ConfigBuildService(ROOT, lambda _m: None).build({
                "devices": [_device(rows)], "activities": [],
                "settings": {"remote": remote, "out_file": str(out)}})
        assert not out.exists()


def test_a_second_key_two_commands_share_is_warned_of_on_opening(qapp_or_skip):
    page = _page(_device())
    assert not page._dup_lbl.isHidden()
    said = page._dup_lbl.text()
    assert "Menu has Alpha and Zeta" in said and "No configuration can be built" in said
    assert "wins" not in said and said.isascii()
    assert "Exit" not in said and "VolumeMute" not in said


def test_the_picture_names_both_commands_and_takes_neither_s_side(qapp_or_skip):
    from afterglow.gui.keys_view import ASSIGNED, CHANGED
    page = _page(_device())
    page.refresh_picture()
    state, said = page.keys_view._states["Menu"]
    assert state == CHANGED and "Alpha and Zeta" in said
    assert page.keys_view._states["Exit"] == (ASSIGNED, "Exit: sends Zeta")
    assert not page.clash_legend.isHidden()


def test_the_warning_goes_once_each_key_has_one_command(qapp_or_skip):
    page = _page(_device())
    page._place("Menu", 0)
    assert page._dup_lbl.isHidden() and page.clash_legend.isHidden()
    assert page._hard_slots(1) == ["Exit"]
    assert page.keys_view._states["Menu"][1] == "Menu: sends Alpha"


def test_a_model_picked_in_its_place_is_checked_and_a_rename_followed(qapp_or_skip):
    page = _page(_device([ROWS[0]]))
    assert page._dup_lbl.isHidden()
    page.load_template(_device())
    assert not page._dup_lbl.isHidden() and not page.clash_legend.isHidden()
    assert "Alpha and Zeta" in page.keys_view._states["Menu"][1]
    page.table.item(0, 0).setText("Guide")
    assert "Menu has Guide and Zeta" in page._dup_lbl.text()
    page.load_template(_device([ROWS[0]]))
    assert page._dup_lbl.isHidden()


def test_only_what_stops_a_build_is_warned_of(qapp_or_skip):
    """A key this remote does not have, and a command it cannot send, are left out of a
    build before its keys are looked at."""
    lost = [["A", "", "", "", "VolumeMute"], ["B", "", "", "", "NoSuchKey"],
            ["C", "", "", "", "NoSuchKey"]]
    assert _page(_device(lost))._dup_lbl.isHidden()
    device = _device()
    device["signals"]["Zeta"] = ir_signal.backend_opaque(
        {"harmony-pk": {"format": "command-code", "code": "0x0100F40103000100A90000",
                        "protocol_block_id": "0123456789ab"}},
        name="Zeta", provenance={"kind": "imported-config"})
    page = _page(device, "harmony-650")
    assert page._cannot_send(device["signals"]["Zeta"]) and page._dup_lbl.isHidden()


def test_the_page_and_the_build_find_the_same_keys():
    profile = remotes.get("harmony-900")
    device = _device([*ROWS, ["Third", "", "", "", ["Menu", "VolumeMute"]]])
    assert project_devices.keys_in_conflict(device, profile) == {
        "Menu": ["Alpha", "Zeta", "Third"], "VolumeMute": ["Other", "Third"]}
    assert len(list(project_devices.key_conflicts(device, profile))) == 3
