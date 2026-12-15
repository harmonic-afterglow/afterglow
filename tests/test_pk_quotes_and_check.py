"""A `"` in a 900/1100 name builds and reads back, and a build whose file fails the
backend's own check is refused instead of kept (#20)."""
from __future__ import annotations

import contextlib
import io
from pathlib import Path

import pytest

import projects
from afterglow import importer

ROOT = Path(__file__).resolve().parents[1]


def _quoted(remote):
    project = projects.project_for(remote)
    tv = project["devices"][0]
    tv["label"] = 'TV 55"'
    row = tv["commands"][0]
    old = row[0]
    row[0] = row[1] = 'Power "On"'
    tv["signals"][row[0]] = tv["signals"].pop(old)
    tv["power_on_cmd"] = row[0]
    project["activities"][0]["label"] = 'Watch "TV"'
    return project


@pytest.mark.parametrize("remote", ["harmony-900", "harmony-1100"])
def test_a_quote_in_a_name_builds_and_reads_back(remote, tmp_path):
    from afterglow.build_service import ConfigBuildService
    project = _quoted(remote)
    out = tmp_path / "q.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
        back = importer.import_file(out).project
    assert 'TV 55"' in [device["label"] for device in back["devices"]]
    assert 'Watch "TV"' in [activity["label"] for activity in back["activities"]]
    tv = next(device for device in back["devices"] if device["label"] == 'TV 55"')
    assert 'Power "On"' in [row[0] for row in tv["commands"]]


def test_a_build_that_fails_its_own_check_is_not_kept(tmp_path, monkeypatch):
    from afterglow.backends.harmony_pk import backend
    from afterglow.build_service import ConfigBuildService

    def refuse(_payload, _profile):
        raise ValueError("UserConfiguration.xml is not well-formed")
    monkeypatch.setattr(backend, "validate_payload", refuse)
    project = projects.project_for("harmony-900")
    out = tmp_path / "bad.ezhex"
    project["settings"]["out_file"] = str(out)
    with contextlib.redirect_stdout(io.StringIO()), \
            pytest.raises(ValueError, match="did not pass its own check, so it was not kept"):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
    assert not out.exists()
