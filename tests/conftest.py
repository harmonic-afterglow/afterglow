"""Shared fixtures.

Real configurations are never committed (see `configs/README.md`), so every test that
needs one asks for it and **skips** when it is absent. A contributor without a Harmony
still gets a useful run; a maintainer with dumps gets the full one.
"""
import contextlib
import io
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

# Nothing a test does may land in the real user's folders. Opening the main window moves
# the device library into Documents, a bundle test unpacks a project there and the logo
# test prepares pictures there - all of which reached a real home directory before
# these were set. Set before `afterglow` is imported, since `paths` caches its answers.
_SANDBOX = Path(__import__("tempfile").mkdtemp(prefix="afterglow-tests-"))
# and taken away afterwards: every run used to leave its sandbox in the temp folder
__import__("atexit").register(__import__("shutil").rmtree, _SANDBOX, ignore_errors=True)
for _name, _folder in (("AFTERGLOW_HOME", "Documents/Afterglow"),
                       ("XDG_DATA_HOME", "data"), ("XDG_CACHE_HOME", "cache"),
                       ("XDG_CONFIG_HOME", "config")):
    os.environ[_name] = str(_SANDBOX / _folder)
# Builds stamp the time they were made; comparing two builds byte for byte needs the
# same stamp in both. `test_last_updated.py` clears this to check the real clock.
os.environ.setdefault("SOURCE_DATE_EPOCH", "1767225600")

# The application's settings, QSettings("Afterglow", "Afterglow"), are the registry on
# Windows and a plist on macOS, which none of the folders above move: the suite wrote the
# developer's own last project, default remote and first-start answers there. Every
# QSettings the code makes by organisation and application name (or with none) is a
# file in the sandbox instead, on every platform; one made with a file of its own is left
# as it is. `setDefaultFormat` alone would not do: Qt keeps the native format for the
# (organisation, application) constructor.
SETTINGS_FOLDER = _SANDBOX / "settings"
try:
    import afterglow.qt.QtCore as _qtcore
except ImportError:                       # no Qt binding: nothing here uses QSettings
    _qtcore = None
if _qtcore is not None:
    _Native = _qtcore.QSettings

    class _SandboxSettings(_Native):
        def __init__(self, *args, **kwargs):
            if all(isinstance(a, str) for a in args) and len(args) <= 2 and not kwargs:
                organisation = args[0] if args else "Unknown Organization"
                application = args[1] if len(args) > 1 else organisation
                path = SETTINGS_FOLDER / organisation / f"{application}.ini"
                super().__init__(str(path), _Native.Format.IniFormat)
            else:
                super().__init__(*args, **kwargs)

    _Native.setDefaultFormat(_Native.Format.IniFormat)
    _Native.setPath(_Native.Format.IniFormat, _Native.Scope.UserScope, str(SETTINGS_FOLDER))
    _qtcore.QSettings = _SandboxSettings

# The suite does not go online: a dialog test that opened the online catalogues fetched
# GitHub's indexes, two seconds on a good day and fifty on a bad one, and failed with no
# network. A host name other than this machine's is refused as no network would refuse it
# (an OSError the application already handles). AFTERGLOW_TESTS_ONLINE=1 lets it through.
if not os.environ.get("AFTERGLOW_TESTS_ONLINE"):
    import socket as _socket

    _getaddrinfo = _socket.getaddrinfo

    def _offline(host, *args, **kwargs):
        name = host.decode() if isinstance(host, bytes) else str(host or "")
        if name not in ("", "localhost", "::1") and not name.startswith("127."):
            raise OSError(f"the tests do not go online (asked for {name})")
        return _getaddrinfo(host, *args, **kwargs)

    _socket.getaddrinfo = _offline

    # Refused before HTTPS is set up, too: urlopen builds its SSL context - loading the
    # system's certificates - before it looks the host up, and doing that in a dialog's
    # background thread crashed Python 3.11 on CI (a segfault in load_default_certs).
    import urllib.request as _request
    from urllib.parse import urlsplit as _urlsplit

    _urlopen = _request.urlopen

    def _urlopen_offline(url, *args, **kwargs):
        target = url.full_url if isinstance(url, _request.Request) else str(url)
        parts = _urlsplit(target)
        if parts.scheme in ("http", "https") and parts.hostname not in (
                "localhost", "::1") and not (parts.hostname or "").startswith("127."):
            raise OSError(f"the tests do not go online (asked for {parts.hostname})")
        return _urlopen(url, *args, **kwargs)

    _request.urlopen = _urlopen_offline

from afterglow import ezhex, ir_protocol  # noqa: E402

# The suite builds with the protocol definitions the application ships (library/
# protocols): the basic ones Flipper-IRDB, IRDB and the Logitech archive all name.
# `test_a_configuration_imports_with_no_protocols_installed` points at an empty directory
# to check that an import needs none. Exported so a test building in a subprocess uses the
# same library.
_PROTOCOLS = ROOT / "src" / "afterglow" / "library" / "protocols"
ir_protocol.LIBRARY = _PROTOCOLS
os.environ.setdefault("AFTERGLOW_PROTOCOLS", str(_PROTOCOLS))
# no automatic update check (updates.py): a test asks with a fetch of its own
os.environ.setdefault("AFTERGLOW_NO_UPDATE_CHECK", "1")

# Every real configuration the maintainer may have, in the order tests prefer them.
# Dumps read off real remotes. Deliberately NOT any config Afterglow produced: a
# build output cannot testify that the tool matches the format, only that it agrees
# with itself - and an old one freezes in whatever was wrong when it was made.
CONFIGS = ["configs/mine/dump.ezhex",
           "configs/donor-1/backup.ezhex",
           "configs/donor-2/backup.ezhex",
           "configs/donor-3/backup.ezhex",
           "configs/donor-4/backup.ezhex",
           # A Harmony 900 owner's own backups from 2020 on: eleven configurations
           # Logitech generated, several of one household over the years.
           *sorted(f"configs/donor-5/{path.name}"
                   for path in (ROOT / "configs" / "donor-5").glob("*.ezhex"))]


# Harmony 1100 configurations, kept apart: every test written against CONFIGS assumes a
# Harmony 900.
CONFIGS_1100 = sorted(f"configs/1100/{path.name}"
                      for path in (ROOT / "configs" / "1100").glob("*.ezhex"))


# Harmony 688 and 670 configurations (architecture 7, `BMBM`), kept apart for the same reason.
CONFIGS_688 = sorted(f"configs/688/{path.name}"
                     for path in (ROOT / "configs" / "688").glob("*.ezhex"))


@pytest.fixture(scope="session")
def configs_1100():
    found = [ROOT / name for name in CONFIGS_1100 if (ROOT / name).is_file()]
    if not found:
        pytest.skip("no real Harmony 1100 configurations available")
    return found


def donors_of(remote_id: str, folder: Path | None = None) -> list[str]:
    """Every real configuration under configs/ that identifies as `remote_id`.

    For the tests that walk the whole folder: they were written for one remote, and a
    configuration for another is not a counterexample to them. A file that is not a
    configuration, or names a remote no profile knows, is passed over - and nothing else
    is: a fault in reading or identifying would otherwise turn every test using this
    into a skip.
    """
    from afterglow import remotes
    out = []
    for path in sorted((folder or ROOT / "configs").glob("*/*.ezhex")):
        try:
            header, *_rest = ezhex._split(path.read_bytes())
            profile = remotes.identify(header)
        except (OSError, ezhex.NotAnEzhex, remotes.UnknownRemote):
            continue
        if profile.id == remote_id:
            out.append(str(path))
    return out


def existing_configs():
    return [ROOT / name for name in CONFIGS if (ROOT / name).is_file()]


@pytest.fixture(scope="session")
def configs():
    found = existing_configs()
    if not found:
        pytest.skip("no real configurations available")
    return found


@pytest.fixture(scope="session")
def a_config(configs):
    return configs[0]


@pytest.fixture
def unpacked(tmp_path):
    """unpack(config) -> a directory, quietly."""
    def _unpack(config, name="tree"):
        target = tmp_path / name
        with contextlib.redirect_stdout(io.StringIO()):
            ezhex.unpack(str(config), str(target))
        return target
    return _unpack


@pytest.fixture
def build(tmp_path):
    """build(project) -> the written .ezhex path, quietly."""
    from afterglow.build_service import ConfigBuildService

    def _build(project, name="out.ezhex"):
        out = tmp_path / name
        project.setdefault("settings", {})
        project["settings"].update(out_file=str(out), remote="harmony-900",
                                   first_name="Test", last_name="User")
        with contextlib.redirect_stdout(io.StringIO()):
            ConfigBuildService(ROOT, lambda _m: None).build(project)
        return out
    return _build


def payload_of(path):
    raw = Path(path).read_bytes()
    _header, start, size, _checksum = ezhex._split(raw)
    return raw[start:start + size]


def entries_of(path):
    import io as _io
    import zipfile
    return zipfile.ZipFile(_io.BytesIO(payload_of(path)))


# The one Qt application, held for the life of the process. Held only by the session
# fixture, it went when pytest finalised the session - in the middle of the last test's
# teardown, with widgets and garbage from two thousand tests still pointing into it - and
# a CI run segfaulted there now and then.
_QAPP = None


@pytest.fixture(scope="session")
def qapp_or_skip():
    """A Qt application, or skip. Widget placement is worth testing; needing a display
    is not a reason to leave it untested."""
    pytest.importorskip("afterglow.qt.QtWidgets")
    import gc
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if sys.platform == "win32":
        # Qt's offscreen platform looks for fonts only beside Qt itself, finds none on
        # Windows and draws with a placeholder about 12 px a letter: "a 900 px window"
        # could not hold the status bar, and two tests of what fits it failed. Windows'
        # own fonts are what the real window uses.
        os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(
            os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
    from afterglow.qt.QtCore import QEvent
    from afterglow.qt.QtWidgets import QApplication
    global _QAPP
    if _QAPP is None:
        _QAPP = QApplication.instance() or QApplication([])
    # as the application does: cycles are collected on this thread, never on a worker's
    from afterglow.gui.garbage import collect_on_gui_thread
    collect_on_gui_thread()
    yield _QAPP
    # What the tests left behind goes now, while the application is still there for it:
    # widgets waiting on deleteLater, and widgets only a reference cycle kept alive.
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def widest(widget, count: int = 8) -> str:
    """The widgets under ``widget`` that ask for the most width (their minimum, as a
    layout takes it), for a failure message: which one widened a page or a window."""
    from afterglow.qt.QtWidgets import QSizePolicy, QWidget
    rows = []
    for child in widget.findChildren(QWidget):
        if not child.isVisibleTo(widget):
            continue
        ignored = child.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Ignored
        least = max(child.minimumWidth(), 0 if ignored else child.minimumSizeHint().width())
        what = (child.objectName() or child.accessibleName()
                or getattr(child, "text", lambda: "")() or "")
        rows.append((least, type(child).__name__, str(what)[:40], child.width()))
    rows.sort(reverse=True)
    return "; ".join(f"{name} {what!r} least {least} now {now}"
                     for least, name, what, now in rows[:count])


_QT_CALLBACK_ERRORS: list = []


def _record_qt_callback_error(kind, value, trace):
    """An exception raised in a Qt callback (a widget's event handler, a slot): PyQt
    aborts the whole run on one, with no message, unless an excepthook takes it - a
    PyQt5 run died at a drag with nothing said. It is kept and fails the test it was
    raised in, with its traceback."""
    import traceback
    _QT_CALLBACK_ERRORS.append("".join(traceback.format_exception(kind, value, trace)))


sys.excepthook = _record_qt_callback_error


@pytest.fixture(autouse=True)
def _no_qt_callback_errors():
    _QT_CALLBACK_ERRORS.clear()
    yield
    if _QT_CALLBACK_ERRORS:
        errors = list(_QT_CALLBACK_ERRORS)
        _QT_CALLBACK_ERRORS.clear()
        pytest.fail("raised in a Qt callback:\n" + "\n".join(errors), pytrace=False)


@pytest.fixture(autouse=True)
def _collect_between_tests():
    """With collection left to the interface thread's timer, a test rarely runs an event
    loop long enough for it to fire; what falls due is collected here, between tests."""
    yield
    garbage = sys.modules.get("afterglow.gui.garbage")
    if garbage is not None and garbage._timer is not None:
        garbage.collect_if_due()


@pytest.fixture(autouse=True)
def _remote_free_between_tests():
    """The remote is held window-wide (gui/busy.py); a test that takes it and never runs
    its worker to the end must not leave the next test facing "the remote is busy"."""
    yield
    busy = sys.modules.get("afterglow.gui.busy")
    if busy is not None and busy.holder() is not None:
        busy.give(busy.holder())


@pytest.fixture(autouse=True)
def problem_boxes(monkeypatch):
    """A failure's box (gui/problem_box.py) never waits for a click in a test: each one
    shown is kept here, as the problems.Said it showed, for the test to look at."""
    shown = []
    box = sys.modules.get("afterglow.gui.problem_box")
    if box is None:
        try:
            import afterglow.gui.problem_box as box
        except Exception:                                   # noqa: BLE001 - no Qt here
            box = None
    if box is not None:
        monkeypatch.setattr(box, "_present", lambda _box, _modal, said: shown.append(said))
    return shown
class RealDevicesInATest(RuntimeError):
    """Raised when a test uses Windows' device API (windows_driver._api)."""


class _NoDeviceApi:
    """Stands in for windows_driver._api(): any use of it - a call into setupapi or
    cfgmgr, a structure - raises instead of reaching the machine."""

    def __getattr__(self, name):
        raise RealDevicesInATest(f"a test used Windows' device API ({name})")


@pytest.fixture(autouse=True)
def _no_real_usb_devices(monkeypatch):
    """No test sees the USB devices of the machine it runs on. On a Windows PC with a
    sleeping HID remote plugged in, every test that reached an operation's offers found
    it and opened the real keep-awake question, which nobody answers offscreen: the run
    never ended. Both listings report nothing plugged in, and anything else that would
    open Windows' device API - a switch, a restart, a setting - fails instead of reaching
    the machine. A test that fakes one of these itself still does (its monkeypatch comes
    after this one)."""
    from afterglow import windows_awake, windows_driver
    monkeypatch.setattr(windows_awake, "_present", lambda idents: [])
    monkeypatch.setattr(windows_driver, "_each_remote", lambda api: iter(()))
    monkeypatch.setattr(windows_driver, "_api", _NoDeviceApi)


@pytest.fixture(scope="session")
def synthetic_device_templates():
    """Private-library-shaped GUI fixtures containing no real household devices."""
    samsung = "e8f716b9ee19"
    rc6 = "6bd42e0eea79"
    nec = "a7b8a0e6c639"

    def captured(model, protocol, commands, **extra):
        rows = []
        raw = {}
        for index, (name, label) in enumerate(commands):
            rows.append([name, label, "", "", None])
            # A structurally valid Samsung native code. The command byte varies only
            # to keep fixture entries distinct; no physical product is represented.
            command = index & 0xFF
            inverse = command ^ 0xFF
            raw[name] = (
                f"0x0000E8030101000000{command:02X}{inverse:02X}"
                f"0101000000{command:02X}{inverse:02X}")
        return {
            "_template_name": model, "mfr": "Test", "model": model,
            "label": model, "type": "Television", "codec": "nec",
            "protocol": protocol, "commands": rows, "raw_codes": raw, **extra,
        }

    media = captured("Captured Controller", rc6, [("Start", "Start")])
    # RC6 has a different native framing from Samsung.
    media["raw_codes"]["Start"] = "0x0000F40100000100FFC1EFBD00"
    receiver = captured(
        "Captured Receiver", samsung,
        [("PowerOn", "On"), ("PowerOff", "Off"), ("InputCable", "Cable")],
        type="Receiver", inputs=[["Cable", "InputCable"]])
    television = captured(
        "Captured Television", samsung,
        [("PowerOn", "On"), ("PowerOff", "Off"), ("VolumeUp", "Volume Up")],
        power_on_cmd="PowerOn", power_off_cmd="PowerOff", power_delay=10500,
        properties={"IsDisplayDevice": "true", "AlwaysOn": "false"})
    generated = {
        "_template_name": "Generated Player", "mfr": "Test",
        "model": "Generated Player", "label": "Generated Player",
        "type": "MediaCenterPC", "codec": "necext", "protocol": nec,
        "necext_addr": ["E5", "87"], "always_on": True,
        "commands": [["Menu", "Menu", "E5", "40", "Menu"]],
    }
    captures = {
        str(index): {"schema": "afterglow-ir-signal/1", "kind": "waveform",
                     "name": f"Capture {index}", "carrier_hz": 38000,
                     "pulses_us": [900 + index, -450, 560, -560]}
        for index in range(11)
    }
    captured_light = {
        "_template_name": "Captured Light", "mfr": "Test",
        "model": "Captured Light", "label": "Captured Light", "type": "Light",
        "codec": "raw", "protocol": None,
        "commands": [[f"Command{index}", f"Command {index}", "", "", None]
                     for index in range(11)],
        "raw_codes": {f"Command{index}": f"0xFFFF{index:02X}00"
                      for index in range(11)},
        "raw_ir": captures,
    }
    from afterglow import device_json

    return [device_json.to_project_device(device) for device in
            (media, receiver, television, generated, captured_light)]
