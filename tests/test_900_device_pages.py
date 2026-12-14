"""A Harmony 900's screen program turns every element of UserConfiguration.xml into
objects inside a fixed 26 MiB heap, so a device page leaves out what Logitech's leave out:
the commands its hard keys send (2,984 of 3,063 such commands in 16 Logitech 900
configurations are on no page). A page arranged by hand or read from a file is kept as it
is, and the 1100's pages are unchanged."""

from __future__ import annotations

import contextlib
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import projects
from afterglow import ezhex

ROOT = Path(__file__).resolve().parents[1]


def _built(project, path) -> ET.Element:
    from afterglow.build_service import ConfigBuildService
    project["settings"]["out_file"] = str(path)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
    payload = ezhex.read(path.read_bytes()).payload
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        return ET.fromstring(archive.read("userconfig/UserConfiguration.xml"))


def _page(root, label, group="Misc") -> list[str]:
    device = next(d for d in root.findall("Device")
                  if d.findtext("Presentation/Label") == label)
    return [re.sub(r"^\d+_|_Hold$", "", b.findtext("ActionId"))
            for b in device.findall(f"Presentation/ControlGroup[@name='{group}']/Button")]


def test_a_900_device_page_leaves_out_what_its_hard_keys_send(tmp_path):
    project = projects.project_for("harmony-900")
    root = _built(project, tmp_path / "a.ezhex")
    page, keys = _page(root, "Living Room TV"), _page(root, "Living Room TV", "HardButtons")
    assert "Guide" in keys and "Guide" not in page
    assert not set(page) & set(keys)
    assert page                                 # the commands on no key are still there


def test_a_page_arranged_by_hand_or_read_from_a_file_is_kept_as_it_is(tmp_path):
    project = projects.project_for("harmony-900")
    tv = project["devices"][0]
    tv["screen_buttons"] = [["Guide", "Guide"], ["Menu", "Menu"]]
    root = _built(project, tmp_path / "a.ezhex")
    assert _page(root, "Living Room TV")[:1] == ["Guide"]


def test_the_1100_s_device_pages_are_unchanged(tmp_path):
    project = projects.project_for("harmony-1100")
    keyed = next(row for device in project["devices"] for row in device["commands"]
                 if len(row) > 4 and row[4] and row[1])
    device = next(d for d in project["devices"] if keyed in d["commands"])
    root = _built(project, tmp_path / "a.ezhex")
    assert keyed[0] in _page(root, device["label"])


def test_the_screen_page_shows_a_900_device_s_page_as_it_is_built(qapp_or_skip):
    from afterglow import remotes
    from afterglow.gui.device_screen import DeviceScreenPage
    rows = [["Guide", "Guide", "", "", "Guide"], ["Netflix", "Netflix", "", "", None]]
    page = DeviceScreenPage({}, lambda: rows, remote=remotes.get("harmony-900"))
    assert [entry[0] for entry in page.entries()] == ["Netflix"]
    page = DeviceScreenPage({}, lambda: rows, remote=remotes.get("harmony-1100"))
    assert [entry[0] for entry in page.entries()] == ["Guide", "Netflix"]
