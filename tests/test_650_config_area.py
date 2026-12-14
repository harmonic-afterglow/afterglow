"""A Harmony 600, 650, 665 or 700 keeps its configuration from 0x030000 to 0x1E0000,
where its own log begins: 1,769,472 bytes, half the Harmony One's 0x390000 that the
check used before. The limit is the profile's ("space", space.py), the one place it is
kept; a configuration past it is refused at Flash and Export, saying by how much."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

import projects
from afterglow import remotes, space

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("remote", ["harmony-650", "harmony-700"])
def test_the_limit_is_the_configuration_area(remote):
    (measure,) = remotes.get(remote).space["measures"]
    assert measure["true"] == 0x1E0000 - 0x030000 == 1_769_472


def test_an_image_the_size_of_the_area_fits_and_one_byte_more_does_not():
    profile = remotes.get("harmony-650")
    assert space.judge(profile, bytes(1_769_472)).zone == space.OVER_SAFE
    past = space.judge(profile, bytes(1_769_473))
    assert past.zone == space.OVER_TRUE
    assert "1 KB past the Harmony 600 / 650 / 665's limit" in space.refusal_line(
        past, profile.model)


@pytest.mark.parametrize("remote", ["harmony-650", "harmony-700"])
def test_a_build_over_the_area_is_built_and_then_refused(remote, tmp_path, monkeypatch):
    """The build itself refuses it (build_service.fits): space.TooBig, and no file."""
    from afterglow.build_service import ConfigBuildService
    small = replace(remotes.get(remote), space={"measures": [
        {"id": "image", "true": 1000, "safe": 970}]})
    monkeypatch.setattr(remotes, "for_project", lambda project: small)
    project = projects.project_for(remote)
    out = tmp_path / "a.ezhex"
    project["settings"]["out_file"] = str(out)
    with pytest.raises(space.TooBig) as refused:
        ConfigBuildService(ROOT, lambda _m: None, record=False).build(project)
    assert not out.exists()
    assert refused.value.report.zone == space.OVER_TRUE
    _title, heading, body = space.refusal(refused.value.report, "Harmony 650", "flashed")
    assert "so it was not flashed" in heading and "Remove at least" in body
