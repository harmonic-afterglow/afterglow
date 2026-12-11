"""A favourite's new logo whose file name matches a picture the project already has -
an imported or bundled "bbcone.png" - is kept under a name of its own, so the build
sends the new picture; a favourite that already had the old one keeps it."""
from __future__ import annotations

import types

import pytest


@pytest.fixture
def keep(qapp_or_skip):
    from afterglow.gui.tabs import ActivitiesTab

    def run(project, dialog, before=None):
        tab = types.SimpleNamespace(project=project,
                                    _rename_new_logo=ActivitiesTab._rename_new_logo)
        ActivitiesTab._keep_assets(tab, dialog, before)
    return run


def test_a_new_logo_under_a_taken_name_gets_its_own(keep, tmp_path):
    imported = tmp_path / "Imported" / "cfg" / "bbcone.png"
    imported.parent.mkdir(parents=True)
    imported.write_bytes(b"the imported picture")
    chosen = tmp_path / "bbcone.png"
    chosen.write_bytes(b"the picture chosen now")
    project = {"assets": [{"source": str(imported), "name": "bbcone.png"}]}
    before = {"image_buttons": [["BBC One", "channel", 101, "bbcone.png"]]}
    dialog = types.SimpleNamespace(_assets=[str(chosen)], result_spec={"image_buttons": [
        ["BBC One", "channel", 101, "bbcone.png"],            # as it was
        ["BBC One HD", "channel", 102, "bbcone.png"]]})       # set to the new picture
    keep(project, dialog, before)
    names = {asset["name"]: asset["source"] for asset in project["assets"]}
    assert names["bbcone.png"] == str(imported)
    [new] = [name for name in names if name != "bbcone.png"]
    assert new.startswith("bbcone-") and new.endswith(".png")
    assert open(names[new], "rb").read() == b"the picture chosen now"
    old, changed = dialog.result_spec["image_buttons"]
    assert old[3] == "bbcone.png" and changed[3] == new


def test_the_same_picture_under_its_name_is_left_as_it_is(keep, tmp_path):
    imported = tmp_path / "bbcone.png"
    imported.write_bytes(b"one picture")
    project = {"assets": [{"source": str(imported), "name": "bbcone.png"}]}
    dialog = types.SimpleNamespace(_assets=[str(imported)], result_spec={
        "image_buttons": [["BBC One", "channel", 101, "bbcone.png"]]})
    keep(project, dialog)
    assert [asset["name"] for asset in project["assets"]] == ["bbcone.png"]
