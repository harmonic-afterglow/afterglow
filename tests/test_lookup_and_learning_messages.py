"""Finding a device in the online IR databases, typing a code and learning one say
what happened in the person's words (docs/error-messages.md): offline is offline, a
misspelt maker is a spelling, and learning gives Logitech's distance."""
from __future__ import annotations

import pytest

from afterglow import concord, irp, logitech_archive, problems, project_devices


def test_offline_is_said_as_offline_with_urllib_only_in_the_details():
    exc = logitech_archive.Unreachable(
        "could not fetch api/x.json: <urlopen error [Errno -3] Temporary failure in name "
        "resolution>")
    assert isinstance(exc, logitech_archive.ArchiveError)       # callers still catch it
    said = problems.explain(exc, "lookup")
    assert said.full == ("Afterglow could not reach the online IR database. Check the "
                         "internet connection and try again.")
    assert "urlopen" in said.details and not said.fault


def test_the_public_sources_say_offline_the_same_way(monkeypatch):
    from afterglow import public_ir_sources

    def refuse(*_args, **_kwargs):
        raise OSError("Temporary failure in name resolution")
    monkeypatch.setattr(public_ir_sources, "urlopen", refuse)
    with pytest.raises(problems.Problem) as raised:
        public_ir_sources._fetch_text("https://example.invalid/x")
    assert str(raised.value).startswith("Afterglow could not reach the online IR database")


def test_a_misspelt_maker_is_a_spelling_not_an_archive():
    said = problems.say("lookup.no_maker", maker="Sny")
    assert said == ("No maker called 'Sny' in this database. Check the spelling, or pick "
                    "one from the list.")
    assert "archive" not in said


def test_a_model_none_of_whose_codes_can_be_sent_says_what_to_try():
    said = problems.say("lookup.none_sendable", model="Sony KDL-40", remote="Harmony 650")
    assert said.startswith("None of the Sony KDL-40's codes in this database can be sent "
                           "by the Harmony 650")
    assert "learn the keys" in said and "faithfully" not in said


def test_learning_texts_give_logitech_s_distance():
    for text in (problems.say("learn.differ", name="Menu"), problems.say("learn.unusable"),
                 concord.NOTHING_LEARNED):
        assert "5 to 10 cm (2 to 4 inches)" in text and "hand" not in text
        assert text.isascii()


def test_two_commands_of_one_name_are_named():
    device = {"schema": "afterglow-project-device/1", "id": "tv", "label": "TV", "commands": [["Menu", "Menu"], ["Menu", "Menu"]],
              "signals": {}}
    with pytest.raises(problems.Problem) as raised:
        project_devices.validate(device)
    assert "Two commands are both called 'Menu'. Rename one" in str(raised.value)


def test_a_typed_code_out_of_range_says_the_range():
    protocol = irp.parse("{38k,564}<1,-1|1,-3>(16,-8,D:8,1,^108m)[D:0..255]")
    with pytest.raises(irp.IrpError) as raised:
        irp._defaults(protocol, {"D": 300})
    assert str(raised.value) == "D is 300, but it must be 0 to 255"
    with pytest.raises(irp.IrpError, match="^Fill in D$"):
        irp._defaults(protocol, {})


def test_a_picture_saved_interlaced_says_how_to_fix_it():
    import inspect

    from afterglow import imaging
    source = inspect.getsource(imaging)
    assert "save it again without interlacing" in source
    assert "Adam7 interlacing\")" not in source


@pytest.mark.parametrize("catalog", ["corpus_provider.LogitechCatalog",
                                     "public_ir_sources._PublicCatalog"])
def test_a_misspelt_maker_is_not_called_a_fault(catalog):
    import importlib
    module, name = catalog.split(".")
    cls = getattr(importlib.import_module(f"afterglow.{module}"), name)

    class Empty:
        def manufacturers(self, limit=0):
            return []
    with pytest.raises(LookupError) as raised:                  # callers still catch it
        cls.manufacturer(Empty(), "Sny")
    said = problems.explain(raised.value, "lookup")
    assert said.full == ("No maker called 'Sny' in this database. Check the spelling, or "
                         "pick one from the list.")
    assert not said.fault and "fault" not in said.full


def test_failing_to_use_a_chosen_model_does_not_say_the_search_failed():
    from afterglow.gui import device_wizard
    said = device_wizard._said(KeyError("template"), "use_model")
    assert said.startswith("The chosen model's commands were not brought in.")
    assert "could not be searched" not in said
    assert device_wizard._said(OSError("timed out"), "use_model").startswith(
        "Afterglow could not reach the online IR database")
