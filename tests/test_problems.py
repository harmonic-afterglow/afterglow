"""A failure is said in the house style (problems.py): what happened first, what is
safe, what to do; whose it is when it is not the person's; the technical line kept
apart. These pin the key facts of each kind of failure, not every word."""
from __future__ import annotations

import json
import zipfile

import pytest

from afterglow import concord, limits, problems, remotes


def _raised(function):
    try:
        function()
    except Exception as exc:                        # noqa: BLE001
        return exc
    raise AssertionError("nothing was raised")


# whose it is
def test_an_unknown_kind_of_error_is_a_fault_with_the_report_path_and_no_class_name():
    said = problems.explain(KeyError("."), "build")
    assert said.fault
    assert "fault in Afterglow" in said.full and "Help > Save a Problem Report" in said.full
    assert "KeyError" not in said.full and said.details == "KeyError: '.'"
    assert said.full.startswith("The configuration was not built - nothing was sent")


def test_a_plain_value_error_shows_its_reason_and_says_it_may_be_a_fault():
    said = problems.explain(ValueError("device 'TV' has no code for Power"), "build")
    assert not said.fault
    assert said.text.startswith("Device 'TV' has no code for Power.")
    assert "it may be a fault in Afterglow" in said.text
    assert "Help > Save a Problem Report" in said.text


def test_a_problem_written_for_the_person_is_shown_whole():
    said = problems.explain(problems.Problem("Two commands are both called 'Menu'. "
                                             "Rename one.", details="dup"), "device")
    assert said.full == "Two commands are both called 'Menu'. Rename one."
    assert not said.fault and said.details == "dup"


def test_a_count_limit_is_not_called_a_fault():
    row = limits.Limit("devices", "devices", 300, 255, "The project", "Remove devices.")
    said = problems.explain(limits.TooMuch([row]), "build")
    assert not said.fault and "fault" not in said.full
    assert said.full.startswith("The project has 300 devices")


# a remote Afterglow does not support
def _unknown(skin=15, model="Harmony 880"):
    return remotes.UnknownRemote("no profile for identity {...}",
                                 identity={"arch": 8, "skin": skin}, model=model)


def test_an_unsupported_remote_on_import_names_it_says_the_file_is_fine_and_what_to_do():
    said = problems.explain(_unknown(), "import", "my-880.ezhex")
    first = said.full.split(". ")[0]
    assert first == "Afterglow cannot open configurations from the Harmony 880 yet"
    assert "Your file is fine" in said.full and "nothing was changed" in said.full
    assert "Discord or GitHub" in said.full
    assert "identity" not in said.full and "skin" not in said.full
    # the backup hint is kept, out of the main text
    assert "Flash a Configuration File" in said.details
    assert not said.fault


def test_an_unknown_model_number_is_said_as_logitech_s():
    said = problems.explain(_unknown(skin=99, model=None), "import", "x.ezhex")
    assert "Logitech model number 99" in said.full and "skin" not in said.full


def test_a_file_that_names_no_remote_says_to_read_the_remote_again():
    exc = remotes.UnknownRemote("no skin", identity={})
    said = problems.explain(exc, "import", "x.ezhex")
    assert said.full.startswith("'x.ezhex' does not say which remote it came from")
    assert "Read from Remote" in said.full


def test_writing_a_file_for_an_unsupported_remote_says_nothing_was_written():
    said = problems.explain(_unknown(), "flash_file", "backup.ezhex")
    assert "Harmony 880" in said.full and "Nothing was written" in said.full


def test_the_real_identify_names_the_model_from_the_catalogue():
    header = b"<INTENDEDVERSION><PROTOCOL>8</PROTOCOL><SKIN>15</SKIN></INTENDEDVERSION>"
    exc = _raised(lambda: remotes.identify(header))
    assert isinstance(exc, remotes.UnknownRemote) and exc.model == "Harmony 880"
    assert problems.explain(exc, "import", "a.ezhex").full.startswith(
        "Afterglow cannot open configurations from the Harmony 880 yet.")


# files
def test_a_missing_file_is_named_and_not_shown_as_an_errno(tmp_path):
    exc = _raised(lambda: (tmp_path / "gone.json").read_text())
    said = problems.explain(exc, "open", tmp_path / "gone.json")
    assert said.full.startswith("'gone.json' is not there any more")
    assert "Errno" not in said.full


def test_a_non_project_chosen_in_open_project_points_to_import():
    exc = _raised(lambda: json.loads(""))
    said = problems.explain(exc, "open", "remote.ezhex")
    assert "is not an Afterglow project" in said.full
    assert "File > Import .ezhex" in said.full and "Expecting value" not in said.full


def test_a_damaged_archive_on_import_says_damaged():
    said = problems.explain(zipfile.BadZipFile("File is not a zip file"), "import",
                            "x.ezhex")
    assert said.full.startswith("'x.ezhex' is damaged") and "zip" not in said.full


# libconcord, by code and operation
@pytest.mark.parametrize("code, operation, says, safe", [
    (concord.LC_ERROR_CONNECT, "connect", "could not find the remote", "Nothing was changed"),
    (concord.LC_ERROR_CONNECT, "identify", "could not find the remote", "Nothing was changed"),
    (concord.LC_ERROR_OS, "connect", "would not let it open the connection",
     "Nothing was changed"),
    (concord.LC_ERROR, "identify", "was found but did not answer", "Nothing was changed"),
    (3, "read", "Reading the remote stopped part-way", "Nothing on the remote was changed"),
    (4, "write", "Writing stopped part-way", "may not start normally"),
    (6, "write", "Writing stopped part-way", "may not start normally"),
    (concord.LC_ERROR_INVALID_DATA_FROM_REMOTE, "learn", "could not read it",
     "Nothing was saved"),
    (concord.LC_ERROR_IR_OVERFLOW, "learn", "longer than the Harmony can take in",
     "nothing was saved"),
    (concord.LC_ERROR_UNSUPP, "identify", "would not do this", "Nothing was changed"),
])
def test_each_libconcord_failure_says_what_happened_and_what_is_safe(code, operation,
                                                                       says, safe):
    text, fault = concord.said_for(code, operation)
    assert says in text and safe in text
    assert not fault and text.isascii()
    assert "libconcord" not in text and "Error" not in text


def test_a_garbled_learn_gives_logitech_s_distance_not_a_hand_s_width():
    text, _ = concord.said_for(concord.LC_ERROR_INVALID_DATA_FROM_REMOTE, "learn")
    assert "5 to 10 cm (2 to 4 inches)" in text and "hand" not in text
    assert "5 to 10 cm" in concord.NOTHING_LEARNED and "hand" not in concord.NOTHING_LEARNED


def test_a_failure_that_keeps_happening_asks_for_a_report():
    for code, operation in ((concord.LC_ERROR, "identify"), (3, "read"), (4, "write")):
        text, _ = concord.said_for(code, operation)
        assert "Help > Save a Problem Report" in text


def test_remote_error_keeps_libconcord_s_words_in_the_details():
    class Library:
        def lc_strerror(self, _err):
            return b"Unknown error"
    remote = object.__new__(concord.Remote)
    remote.lib = Library()
    exc = _raised(lambda: remote._check(concord.LC_ERROR, "identify"))
    said = problems.explain(exc, "identify")
    assert "Unknown error" not in said.full and "Unknown error" in said.details
    assert exc.code == concord.LC_ERROR and exc.operation == "identify"


# form (house style rule 6)
def test_every_shared_sentence_is_plain_ascii_without_python_quoting():
    for key, text in problems.TEXT.items():
        assert text.isascii(), key
        assert "Errno" not in text and "!r" not in text, key
        assert "→" not in text and "•" not in text, key


def test_the_unsupported_remote_box_shows_the_backup_hint_under_show_details(
        qapp_or_skip, monkeypatch):
    """A box that is not a fault still has Show Details: the keep-the-file hint is in
    it, and there is no report button."""
    from afterglow.gui import problem_box
    boxes = []
    monkeypatch.setattr(problem_box, "_present", lambda box, _modal, _said: boxes.append(box))
    problem_box.show(None, "Import Failed",
                     problems.explain(_unknown(), "import", "my-880.ezhex"))
    box, = boxes
    assert box.text().startswith("Afterglow cannot open configurations from the Harmony 880")
    assert "Settings > Flash a Configuration File" in box.detailedText()
    assert problem_box.REPORT_BUTTON not in [button.text() for button in box.buttons()]


def test_an_os_error_without_a_number_reads_as_its_own_sentence():
    said = problems.explain(OSError("The cache could not be checked."), "device")
    assert said.text.startswith("The cache could not be checked.\n\n")
    assert "would not let Afterglow use" not in said.full
    # one with a number but no file names the file in lower case mid-sentence
    said = problems.explain(OSError(5, "Input/output error"), "open")
    assert "would not let Afterglow use the file (input/output error)" in said.full


def test_git_missing_is_said_with_what_to_install(monkeypatch):
    from afterglow import afterglow_sources

    def no_git(*_args, **_kwargs):
        raise FileNotFoundError(2, "No such file or directory", "git")
    monkeypatch.setattr(afterglow_sources.subprocess, "run", no_git)
    with pytest.raises(problems.Problem) as raised:
        afterglow_sources._git("status")
    said = problems.explain(raised.value, "lookup")
    assert said.full.startswith("Afterglow needs Git to use an external device database")
    assert "The file" not in said.full and not said.fault and "git" in said.details


def test_a_problem_s_details_reach_the_log(qapp_or_skip, caplog):
    from afterglow.gui import problem_box
    exc = problems.Problem("'x.ezhex' is not a Harmony configuration file.",
                           "too short for a GSGD header: 12 bytes")
    with caplog.at_level("ERROR", logger="afterglow"):
        problem_box.report(None, "Import", exc, "import", "x.ezhex")
    assert "too short for a GSGD header: 12 bytes" in caplog.text
