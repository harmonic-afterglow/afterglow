"""A 5xx activity whose name is too long for the remote's menu: its name is cut ("Watch
a Movie in t.."), and so are its pages' titles and its Sound and Picture layouts' - the
same way. The import told the activity's pages by their titles, so a layout's screen
was read as a page of the activity (its buttons after six empty places) and the layouts
themselves were not found (both read as none). The layouts are now the screens the
activity's start screen's Sound and Picture keys open."""
from __future__ import annotations

import contextlib
import copy
import io
from pathlib import Path

import projects
from afterglow import importer
from afterglow.build_service import ConfigBuildService

ROOT = Path(__file__).resolve().parents[1]


def _round_trip(label: str, tmp_path) -> dict:
    project = projects.project_for("harmony-555")
    tv = project["devices"][0]
    some = next(iter(tv["signals"].values()))
    # a TV with picture settings: its default Picture layout shows them as buttons
    for name in ("PictureModeDynamic", "PictureModeMovie"):
        tv["signals"][name] = dict(copy.deepcopy(some), name=name)
        tv["commands"].append([name, name, "", "", None])
    project["activities"][1]["label"] = label
    out = tmp_path / f"{len(label)}.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
        return importer.import_file(out).project["activities"][1]


def test_a_cut_activity_name_keeps_its_buttons_and_its_layouts(tmp_path):
    whole = _round_trip("Watch a Movie", tmp_path)
    cut = _round_trip("Watch a Movie in the Living Room", tmp_path)
    assert cut["label"].endswith("..")
    names = [button[0] for button in cut.get("soft_buttons") or [] if button]
    assert names == ["Popcorn", "Subtitle"]
    # the defaults, as for a name that fits: nothing stored
    assert cut.get("layouts") == whole.get("layouts") is None
