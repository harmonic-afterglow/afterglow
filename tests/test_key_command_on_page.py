"""A Harmony 650/700 device page leaves out a command a key sends, as Logitech's pages
nearly always do (keys.off_device_page). A real 700 backup shows one of the few
exceptions: its TV's Guide is on the Guide key and also on the device's page. Rebuilt, the key still
sends Guide; the page button was gone, so an import of the rebuild read Guide with no
page label. The import now keeps such a page as the device's own (screen_buttons) -
found in wave 3 on a tester's 700 backup."""
from __future__ import annotations

import contextlib
import io

import projects
from conftest import ROOT


def _rebuilt(tmp_path):
    from afterglow import importer
    from afterglow.build_service import ConfigBuildService
    project = projects.project_for("harmony-700")
    tv = project["devices"][0]
    [guide] = [row for row in tv["commands"] if row[0] == "Guide"]
    assert guide[1] == "Guide" and "Guide" in (guide[4] if isinstance(guide[4], list)
                                                else [guide[4]])
    tv.pop("screen_buttons", None)          # a page built from labels, as an import has
    out = tmp_path / "built.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
        back = importer.import_file(out).project
    return {row[0]: row for row in back["devices"][0]["commands"]}


def test_the_guide_key_still_sends_guide(tmp_path):
    row = _rebuilt(tmp_path)["Guide"]
    assert "Guide" in (row[4] if isinstance(row[4], list) else [row[4]])


def test_a_page_that_shows_a_key_s_own_command_keeps_it_through_a_rebuild(tmp_path):
    """The import keeps such a page as the device's own (screen_buttons), so a rebuild
    of what was read still shows Guide on the page."""
    from afterglow import importer
    from afterglow.build_service import ConfigBuildService
    project = projects.project_for("harmony-700")
    tv = project["devices"][0]
    tv["screen_buttons"] = [[row[0], row[1]] for row in tv["commands"] if row[1]]
    assert ["Guide", "Guide"] in tv["screen_buttons"]

    def round_trip(source, name):
        source["settings"]["out_file"] = str(tmp_path / name)
        with contextlib.redirect_stdout(io.StringIO()):
            ConfigBuildService(ROOT, lambda _m: None).build(source)
            return importer.import_file(tmp_path / name).project

    read = round_trip(project, "first.ezhex")
    assert ["Guide", "Guide"] in read["devices"][0]["screen_buttons"]
    again = round_trip(read, "again.ezhex")
    rows = {row[0]: row for row in again["devices"][0]["commands"]}
    assert rows["Guide"][1] == "Guide"
