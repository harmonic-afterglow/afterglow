"""A Harmony 600, 650, 665 or 700 keeps its configuration from 0x030000 to 0x1E0000,
where its own log begins: 1,769,472 bytes, half the Harmony One's 0x390000 that the
check used before. A build past it is refused saying by how much."""
from __future__ import annotations

import contextlib
import io
from pathlib import Path

import pytest

import projects
from afterglow.backends.harmony_650 import gspm

ROOT = Path(__file__).resolve().parents[1]


def test_the_limit_is_the_configuration_area():
    assert gspm.MAX_SAFE_SIZE == 0x1E0000 - 0x030000 == 1_769_472


def test_an_image_the_size_of_the_area_passes_the_size_check():
    with pytest.raises(ValueError) as caught:
        gspm.validate(bytes(gspm.MAX_SAFE_SIZE))      # zeros: refused, but not for size
    assert "room for" not in str(caught.value)


def test_one_byte_over_is_refused_saying_by_how_much():
    with pytest.raises(ValueError, match=r"1,769,473 bytes, 1 more than the 1,769,472"):
        gspm.validate(bytes(gspm.MAX_SAFE_SIZE + 1))


@pytest.mark.parametrize("remote", ["harmony-650", "harmony-700"])
def test_a_build_over_the_area_is_refused_in_plain_words(remote, tmp_path, monkeypatch):
    from afterglow.build_service import ConfigBuildService
    monkeypatch.setattr(gspm, "MAX_SAFE_SIZE", 1000)
    project = projects.project_for(remote)
    project["settings"]["out_file"] = str(tmp_path / "a.ezhex")
    with contextlib.redirect_stdout(io.StringIO()), \
            pytest.raises(Exception, match=r"more than the 1,000 a Harmony 600, 650, 665 or 700"):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
