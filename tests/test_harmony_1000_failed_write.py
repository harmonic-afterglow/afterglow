"""The Harmony 1000 deletes its old configuration before it looks at the new one. So what
its own firmware, run in an emulator, could not live with is refused before a write
(config.Configuration.damage), and a write that stops is answered with what brought the
emulated remote back from where it stopped (the profile's `write_stopped`).
Format reference: docs/harmony_1000/configuration.md
"""
import io
import random
import types
import zipfile
from pathlib import Path

import pytest

from afterglow import concord, ezhex, prewrite, remotes
from afterglow.backends.harmony_1000 import backend, config, generate
from afterglow.gui import remote_ops
from test_harmony_1000_generate import SCAFFOLD, project

PROFILE = remotes.get("harmony-1000")
CONFIGS = sorted((Path(__file__).resolve().parent.parent / "configs" / "1000")
                 .glob("*/Config.EzHex"))


@pytest.fixture(scope="module")
def good() -> bytes:
    return generate.build(project(), directory=SCAFFOLD)[0]


def changed(jar: bytes, drop=lambda name: False, change=lambda name, data: data) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(jar)) as old, zipfile.ZipFile(out, "w") as new:
        for info in old.infolist():
            if not drop(info.filename):
                new.writestr(info, change(info.filename, old.read(info)), info.compress_type)
    return out.getvalue()


def _cut_menu(name, data):
    return data[:40] + bytes(len(data) - 40) if name.startswith("data/menu/") else data


def _cut_setup(name, data):
    return data[:len(data) // 2] if name == config.USER_CONFIGURATION else data


CONTEXT = "com/logitech/harmony/remoteuitoolkit/context/Context.class"
BAD = {
    "cut short": (lambda jar: jar[:len(jar) * 6 // 10], "not a whole jar"),
    "no zip": (lambda _jar: random.Random(1).randbytes(300_000), "not a whole jar"),
    "one byte of it changed": (
        lambda jar: jar[:200_000] + bytes([jar[200_000] ^ 255]) + jar[200_001:],
        "not a whole jar"),
    "no infrared store": (
        lambda jar: changed(jar, lambda name: name == "data/SsIr.bin"), "no data/SsIr.bin"),
    "no sound": (
        lambda jar: changed(jar, lambda name: name.startswith("sound/")), "under sound/"),
    "screens that cannot be read": (
        lambda jar: changed(jar, change=_cut_menu), r"data/menu/.* cannot be read"),
    "a setup that cannot be read": (
        lambda jar: changed(jar, change=_cut_setup), "userconfiguration.bin cannot be read"),
    "no screens": (
        lambda jar: changed(jar, lambda name: name.startswith("data/menu/")), "no screen"),
    "no toolkit": (
        lambda jar: changed(jar, lambda name: name.endswith(".class")), "context.Main"),
    "one class missing": (
        lambda jar: changed(jar, lambda name: name == CONTEXT), "context/Context, which"),
}


@pytest.mark.parametrize("damage", BAD)
def test_a_configuration_the_remote_could_not_start_on_is_refused_before_a_write(good, damage):
    make, said = BAD[damage]
    with pytest.raises(ValueError, match=said):
        backend.validate_payload(make(good), PROFILE)


def test_the_refusal_says_that_nothing_was_written(good, tmp_path):
    payload = BAD["one class missing"][0](good)
    path = tmp_path / "bad.ezhex"
    path.write_bytes(ezhex.wrap(payload, PROFILE))
    with pytest.raises(prewrite.Refused, match="so nothing was written") as raised:
        prewrite.file_checks(path)
    assert "context/Context" in raised.value.details


def test_what_afterglow_builds_and_what_logitech_built_is_whole(good):
    assert config.read(good).damage() == []
    for path in CONFIGS:
        assert config.read(path).damage() == []


# -- after a write that stopped --------------------------------------------------------

class _Library:
    """libconcord's update, stopping with an error at a stage."""

    def __init__(self, stage):
        self.stage = stage

    def read_and_parse_file(self, _path, kind):
        kind._obj.value = concord.LC_FILE_TYPE_CONFIGURATION
        return 0

    def update_configuration(self, callback, *_args):
        for stage in (8, 11, 13):
            callback(stage, 0, 1, 2, 0, None, None)
            if stage == self.stage:
                return 4
        return 0

    def delete_opfile_obj(self):
        pass

    def lc_strerror(self, _error):
        return b"Error writing"


IDENTITY = {"arch": 11, "skin": 49, "flash": PROFILE.flash, "board": PROFILE.board,
            "model": "Harmony 1000", "can_write": True, "can_read": False}


class _Remote(concord.Remote):
    def __init__(self, stage, identity=IDENTITY):
        self.lib, self._identity, self.last_restart_error = _Library(stage), identity, None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def identity(self, on_progress=None):
        return dict(self._identity)


def flashed(monkeypatch, tmp_path, good, stage) -> str:
    path = tmp_path / "new.ezhex"
    path.write_bytes(ezhex.wrap(good, PROFILE))
    worker = types.SimpleNamespace(
        kwargs={"path": path, "force": True}, _remote=lambda: _Remote(stage),
        _on_progress=None, log=types.SimpleNamespace(emit=lambda _m: None),
        warning=types.SimpleNamespace(emit=lambda _m: None))
    with pytest.raises(concord.RemoteError) as raised:
        remote_ops.RemoteWorker._flash(worker)
    return str(raised.value)


def test_a_write_stopped_at_its_last_step_says_to_write_again_at_once(
        monkeypatch, tmp_path, good):
    said = flashed(monkeypatch, tmp_path, good, 13)
    assert "stopped at its last step" in said and "Do not unplug the remote" in said
    assert "While it still answers, write a backup" in said
    assert "take its battery out for a few seconds" not in said


def test_a_write_interrupted_while_sending_says_to_restart_first(monkeypatch, tmp_path, good):
    said = flashed(monkeypatch, tmp_path, good, 11)
    assert "still have its old configuration" in said
    assert said.index("Restart it first") < said.index("write again")


def test_the_advice_names_the_backup_and_never_a_key_combination_for_safe_mode():
    remote = _Remote(None)
    for stage in (11, 13):
        remote._last_stage = stage
        backup = Path("/home/x/Backups/a.ezhex")
        said = remote_ops._write_stopped(remote, IDENTITY, backup)
        assert "'a.ezhex'" in said and str(backup.parent) in said and said.isascii()
        assert "{" not in said and "touch the four corners" in said
        safe_mode = said[said.index("Safe Mode"):]
        assert "press" not in safe_mode.lower() and "hold" not in safe_mode.lower()


def test_a_remote_whose_profile_says_nothing_keeps_the_usual_advice():
    assert remote_ops._write_stopped(_Remote(13), {**IDENTITY, "skin": 60}) is None


def test_half_of_the_advice_fails_when_the_library_loads():
    with pytest.raises(ValueError, match="write_stopped needs"):
        remotes._write_stopped("x", {"finishing": "{again}"})
