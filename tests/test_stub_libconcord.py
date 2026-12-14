"""Every libconcord failure, through the real ctypes path, said as problems.py says it.

tests/stub_libconcord/stub_libconcord.c is a stand-in libconcord that answers as a
Harmony One and fails the step STUB_LIBCONCORD_FAIL names with libconcord's own code and
message; it touches no device. It is built here and loaded through AFTERGLOW_LIBCONCORD,
as the real one is, so each mapping in concord.said_for is pinned end to end - and the
screenshots in the error-messages report came from it."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import projects
from afterglow import concord, problems

STUB = Path(__file__).parent / "stub_libconcord" / "stub_libconcord.c"


@pytest.fixture(scope="module")
def stub(tmp_path_factory):
    compiler = shutil.which("cc") or shutil.which("gcc")
    if compiler is None or sys.platform == "win32":
        pytest.skip("no C compiler to build the stub libconcord")
    built = tmp_path_factory.mktemp("stub") / "libconcord-stub.so"
    subprocess.run([compiler, "-shared", "-fPIC", "-o", str(built), str(STUB)], check=True)
    return built


@pytest.fixture
def failing(stub, monkeypatch):
    monkeypatch.setenv("AFTERGLOW_LIBCONCORD", str(stub))
    monkeypatch.delenv("STUB_LIBCONCORD_FAIL_FILE", raising=False)

    def at(step):
        monkeypatch.setenv("STUB_LIBCONCORD_FAIL", step)
    return at


@pytest.fixture(scope="module")
def one_file(tmp_path_factory):
    import contextlib
    import io

    from afterglow.build_service import ConfigBuildService
    out = tmp_path_factory.mktemp("one") / "living-room.ezhex"
    project = projects.project_for("harmony-one")
    project["settings"].update(out_file=str(out), first_name="Test", last_name="User")
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(Path(__file__).resolve().parents[1], lambda _m: None).build(project)
    return out


def _said(work):
    with pytest.raises(concord.RemoteError) as raised:
        with concord.Remote() as remote:
            work(remote)
    return raised.value, problems.explain(raised.value, "other")


def test_the_stub_answers_as_a_harmony_one(failing):
    failing("")
    with concord.Remote() as remote:
        identity = remote.identity()
    assert identity["skin"] == 54 and identity["arch"] == 12


def test_not_found(failing):
    failing("not_found")
    exc, said = _said(lambda remote: remote.identity())
    assert said.full.startswith("Afterglow could not find the remote. Nothing was changed.")
    assert "USB data cable" in said.full and "Logitech's software is closed" in said.full
    assert "NOTE" not in said.full and "NOTE" in exc.details and exc.code == 11


def test_found_but_no_answer(failing):
    failing("no_answer")
    exc, said = _said(lambda remote: remote.identity())
    assert said.full.startswith("The remote was found but did not answer.")
    assert "Help > Save a Problem Report" in said.full
    assert "Unknown error" not in said.full and "Unknown error" in exc.details


def test_read_stopped_part_way(failing, tmp_path):
    failing("read")
    exc, said = _said(lambda remote: remote.save_config(tmp_path / "x.ezhex"))
    assert said.full.startswith("Reading the remote stopped part-way. Nothing on the "
                                "remote was changed.")
    assert exc.code == 3 and "Error while reading" in exc.details


def test_invalid_data_while_learning(failing):
    failing("learn")
    exc, said = _said(lambda remote: remote.learn())
    assert said.full.startswith("The Harmony heard a signal but could not read it.")
    assert "5 to 10 cm (2 to 4 inches)" in said.full and exc.code == 2


@pytest.mark.parametrize("step, code, words", [
    ("write", 4, "Error while writing"), ("erase", 6, "Error while erasing"),
    ("verify", 7, "Error while verifying")])
def test_write_erase_or_verify_stopped(failing, one_file, step, code, words):
    failing(step)
    exc, said = _said(lambda remote: remote.flash_file(one_file))
    assert said.full.startswith("Writing stopped part-way, so the remote may not start "
                                "normally until a configuration is written to it.")
    assert "Flash a Configuration File" in said.full
    assert exc.code == code and words in exc.details and words not in said.full


def test_too_large_is_refused_before_anything_is_written(failing, one_file):
    failing("too_large")
    exc, said = _said(lambda remote: remote.flash_file(one_file))
    assert said.full.startswith("'living-room.ezhex' is too large for this remote, so "
                                "nothing was written")
    assert "keeps the configuration it has now" in said.full and exc.code == 20


def test_flash_a_configuration_file_names_the_file_not_a_backup(qapp_or_skip, failing,
                                                                one_file):
    """No backup is taken there, so the file itself is what to write again."""
    from afterglow.gui import remote_ops
    failing("write")
    worker = remote_ops.RemoteWorker("flash", None, path=str(one_file))
    said = {}
    worker.done.connect(lambda ok, text: said.update(ok=ok, text=text))
    worker.run()
    assert said["ok"] is False
    assert said["text"].startswith("Writing 'living-room.ezhex' stopped part-way")
    assert "write the file again" in said["text"] and "backup" not in said["text"]
