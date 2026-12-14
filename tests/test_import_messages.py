"""What stops an import is said in the person's words (docs/error-messages.md): a file
that is not a configuration, a damaged one, one Afterglow does not understand (a fault,
the file asked for). These pin the key facts."""
from __future__ import annotations


import pytest

import projects
from afterglow import importer, problems


@pytest.fixture
def built(build):
    return build(projects.project_for("harmony-900"))


def test_a_file_that_is_not_a_configuration_says_what_to_choose(tmp_path):
    path = tmp_path / "notes.ezhex"
    path.write_text("just some text")
    with pytest.raises(problems.Problem) as raised:
        importer.import_file(path)
    said = problems.explain(raised.value, "import", path)
    assert said.full.startswith("'notes.ezhex' is not a Harmony configuration file")
    assert "Read from Remote" in said.full and "INFORMATION" not in said.full


def test_a_truncated_configuration_is_damaged_not_a_format_error(built, tmp_path):
    raw = built.read_bytes()
    cut = tmp_path / "cut.ezhex"
    cut.write_bytes(raw[:len(raw) * 6 // 10])
    with pytest.raises(problems.Problem) as raised:
        importer.import_file(cut)
    said = problems.explain(raised.value, "import", cut)
    assert said.full.startswith("'cut.ezhex' is damaged")
    assert "copy it again" in said.full and not said.fault
    for word in ("CRC", "zip", "GSPM", "checksum mismatch", "Error -3"):
        assert word not in said.full


def test_a_whole_file_afterglow_cannot_read_is_a_fault_and_asks_for_the_file(
        built, monkeypatch):
    def broken(*_args, **_kwargs):
        raise KeyError("Power")
    monkeypatch.setattr(importer, "import_result", broken)
    with pytest.raises(problems.Fault) as raised:
        importer.import_file(built)
    said = problems.explain(raised.value, "import", built)
    assert said.fault
    assert "does not understand yet - not something you did" in said.full
    assert "send us the file" in said.full and "KeyError" in said.details


def test_an_800_mark_refusal_is_said_for_the_person_not_as_a_fault():
    from afterglow.backends.harmony_800 import mark
    assert issubclass(mark.NotAfterglow, problems.Problem)
    said = problems.explain(mark.NotAfterglow(mark.DAMAGED, details="crc"), "import")
    assert not said.fault and said.details == "crc"
    assert "it may be a fault" not in said.full
