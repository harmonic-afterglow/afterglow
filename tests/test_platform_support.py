"""What the tool claims about the platform it is running on.

Only Linux has ever reached a remote. That is not a libconcord limitation - the remote
enumerates as a USB network adapter and then waits for a DHCP server to lease it
169.254.1.2, which Logitech's Windows driver used to provide. Nothing here and nothing in
Concordance automates that off Linux; Concordance's own helper is bash, dnsmasq, nmcli
and udev.

Most people who run this will be on Windows or macOS, so the tool has to say that plainly
before they write to hardware that cannot be recovered from a vendor. It must not simply
fail with a confusing library error, and it must not imply the path is proven.

The buttons deliberately stay enabled: this states what has been tried, it is not a
capability gate, and someone discovering it works on macOS is a report worth having.
"""
import os
import sys
from pathlib import Path

import pytest

from afterglow import concord

ROOT_PACKAGE = Path(__file__).resolve().parent.parent / "src" / "afterglow"


class _StubSettings:
    """UpdateTab saves the settings tab before building; it needs nothing else here."""

    def save(self):
        pass


@pytest.mark.parametrize("platform", ["linux", "darwin", "win32"])
@pytest.mark.parametrize("usb_link", [False, True])
def test_every_supported_platform_says_something_concrete(monkeypatch, platform,
                                                           usb_link):
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(concord, "has_usb_link", lambda: usb_link)
    status, explanation = concord.link_support()
    assert status in ("tested", "untested")
    assert len(explanation) > 40, "an explanation that says nothing is not an explanation"


def test_only_a_platform_someone_has_used_claims_to_be_tested(monkeypatch):
    """The claim this file exists to keep honest.

    Flipping one of these to "tested" requires actually reaching a remote from that
    platform. Linux and Windows qualify; Windows needs Logitech's driver installed. macOS
    qualifies only with Afterglow's own libconcord: there is no working driver for it.
    """
    monkeypatch.setattr(concord, "has_usb_link", lambda: False)
    for platform, expected in (("linux", "tested"), ("win32", "tested"),
                               ("darwin", "untested")):
        monkeypatch.setattr(sys, "platform", platform)
        assert concord.link_support()[0] == expected, platform


def test_an_unknown_platform_is_untested_rather_than_a_crash(monkeypatch):
    monkeypatch.setattr(sys, "platform", "freebsd14")
    status, explanation = concord.link_support()
    assert status == "untested"
    assert explanation


@pytest.mark.parametrize("platform", ["darwin", "freebsd14"])
def test_an_untested_platform_still_says_authoring_works(monkeypatch, platform):
    """The message must not read as "this tool does not work here". The whole format and
    build layer is portable and covered by CI on all three platforms."""
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(concord, "has_usb_link", lambda: False)
    assert "uthoring" in concord.link_support()[1]


@pytest.mark.parametrize("platform,hint", [("linux", "ldconfig"),
                                           ("darwin", "INSTALL.mac"),
                                           ("win32", "libconcord-6.dll")])
def test_the_missing_library_message_fits_the_platform(monkeypatch, platform, hint):
    """`ldconfig` is not advice on Windows."""
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(concord, "LIBRARY_NAMES", ("definitely-not-a-real-library",))
    monkeypatch.setattr(concord.ctypes.util, "find_library", lambda _name: None)
    with pytest.raises(concord.NotAvailable) as raised:
        concord._load()
    assert hint in str(raised.value)
    assert "Building and exporting still work" in str(raised.value), \
        "must say what still works without it"


def test_the_flash_tab_warns_on_an_untested_platform(qapp_or_skip, monkeypatch):
    """The warning has to reach the screen, not just exist in the module.

    macOS, not Windows: Windows is tested, and the tab is deliberately quiet there. The
    one-time driver dialog covers what a Windows user needs.
    """
    from afterglow.qt.QtWidgets import QLabel

    from afterglow.gui.tabs import UpdateTab

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(concord, "has_usb_link", lambda: False)
    tab = UpdateTab({"settings": {}, "devices": [], "activities": []}, _StubSettings())
    shown = " ".join(w.text() for w in tab.findChildren(QLabel))
    assert "untested on this system" in shown


def test_the_flash_tab_stays_quiet_on_linux(qapp_or_skip, monkeypatch):
    from afterglow.qt.QtWidgets import QLabel

    from afterglow.gui.tabs import UpdateTab

    monkeypatch.setattr(sys, "platform", "linux")
    tab = UpdateTab({"settings": {}, "devices": [], "activities": []}, _StubSettings())
    shown = " ".join(w.text() for w in tab.findChildren(QLabel))
    assert "untested on this system" not in shown


def test_the_link_helper_is_materialised_where_a_user_can_run_it(tmp_path, monkeypatch):
    """The path named in any message has to be one `sudo` can actually run.

    The shipped copy is under `site-packages` for an install and inside a mode-700
    temporary extraction directory for a frozen build, so it is copied beside the user's
    own files.
    """
    from afterglow import paths

    # The helper is the application's own storage, not one of the user's documents, so
    # it lives under `data_dir`. Cached for the process and resolved by other tests in
    # this file first, so redirect the function rather than the environment it reads.
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)

    script = paths.usable_helper("harmony_net.sh")
    assert script.is_file(), script
    assert tmp_path in script.parents, "it must live beside the application's own files"
    if os.name == "posix":
        # Windows has no execute bit, and a bash script is not runnable there anyway -
        # the helper is a Linux USB-RNDIS workaround. Asserting the mode everywhere just
        # fails on a platform the file does not apply to.
        assert script.stat().st_mode & 0o111, "the script must be executable"

    # The udev installer reads its rule from beside itself, so the set travels whole.
    beside = {path.name for path in script.parent.iterdir()}
    assert "99-harmony-usbnet.rules" in beside, beside


def test_a_bundled_library_is_found_whatever_the_bundler_named_it(tmp_path, monkeypatch):
    """The bundle is searched by pattern, because the name is not ours to predict.

    `LIBRARY_NAMES` lists what a library is *installed* as; a bundler need not use any of
    them. Given `libconcord.so.6.0.0`, PyInstaller may emit the SONAME `libconcord.so.6`
    or keep the full version. Matching the list exactly yields a bundle that carries the
    library and reports it missing.
    """
    from afterglow import concord

    monkeypatch.setattr(concord.sys, "_MEIPASS", str(tmp_path), raising=False)

    assert concord._bundled_candidates() == [], "nothing to find yet"

    # The exact name the runner produced, which is in no list anywhere.
    versioned = tmp_path / "libconcord.so.6.0.0"
    versioned.write_bytes(b"")
    assert concord._bundled_candidates() == [versioned]

    # And the Windows spelling, which shares no prefix convention with the Unix ones.
    for stale in tmp_path.iterdir():
        stale.unlink()
    dll = tmp_path / "libconcord-6.dll"
    dll.write_bytes(b"")
    assert concord._bundled_candidates() == [dll]


def test_afterglow_libconcord_wins_over_bundled_and_system(monkeypatch, tmp_path):
    """A chosen build is loaded before anything the loader would pick by name."""
    from afterglow import concord

    loaded = []
    monkeypatch.setattr(concord.ctypes, "CDLL", lambda name: loaded.append(name) or name)
    monkeypatch.setattr(concord.sys, "_MEIPASS", str(tmp_path), raising=False)
    (tmp_path / "libconcord.so.6").write_bytes(b"")
    chosen = tmp_path / "fork" / "libconcord.so.6"
    monkeypatch.setenv("AFTERGLOW_LIBCONCORD", str(chosen))
    assert concord._load() == str(chosen)
    assert loaded == [str(chosen)]


def test_afterglow_libconcord_that_will_not_load_is_not_silently_replaced(monkeypatch):
    from afterglow import concord

    def refuse(name):
        raise OSError("cannot open shared object file")
    monkeypatch.setattr(concord.ctypes, "CDLL", refuse)
    monkeypatch.setenv("AFTERGLOW_LIBCONCORD", "/nowhere/libconcord.so.6")
    with pytest.raises(concord.NotAvailable, match="AFTERGLOW_LIBCONCORD"):
        concord._load()


def test_windows_with_upstream_libconcord_still_says_the_driver_is_required(monkeypatch):
    """Two questions, both answered, and neither collapses into the other.

    Windows reads and flashes remotes, so the status is `tested` and the Flash tab stays
    quiet. It still needs Logitech's driver installed first, which is a separate fact
    that survives the platform being proven: gating the notice on the status would hide
    it the moment Windows started working.

    No URL here. Every copy is an archive this project cannot vouch for, and a link in
    the code rots without anyone noticing - Help > Connecting a Remote owns it
    (app.DRIVER_DOWNLOAD), so there is one place to correct.
    """
    from afterglow import concord

    monkeypatch.setattr(concord.sys, "platform", "win32")
    monkeypatch.setattr(concord, "has_usb_link", lambda: False)
    status, explanation = concord.link_support()

    assert status == "tested"
    assert concord.needs_driver(), "a working platform can still need a driver"
    assert "Windows 10 and Windows 11" in explanation
    assert "Harmony Remote Software 7.8" in explanation, "name the software to install"
    assert "Help > Connecting a Remote" in explanation, "point at where the download is"
    assert "README" not in explanation, "the README no longer holds the download"
    assert "http" not in explanation, "a URL here rots; Connecting a Remote owns it"
    assert "http://" not in explanation and "https://" not in explanation, (
        "no download link: every copy is a mirror this project cannot vouch for")


def test_the_driver_reminder_shows_once_and_not_where_it_is_pointless(qapp_or_skip,
                                                                     monkeypatch,
                                                                     tmp_path):
    """Once per platform, and never where the link already works.

    A warning shown on every launch is one people learn to dismiss without reading, which
    is worse than not showing it - so the answer is recorded and not asked again. It is
    also not a blocker: authoring and building need no driver, and someone editing a
    configuration should not meet a hardware dialog at all.
    """
    from afterglow.qt.QtCore import QSettings

    from afterglow import concord
    from afterglow.gui import app as gui_app

    shown = []
    monkeypatch.setattr(gui_app.QMessageBox, "exec", lambda self: shown.append(1))
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(gui_app, "QSettings", lambda *a, **k: settings)

    # Where reaching the remote is already proven, there is nothing to say.
    monkeypatch.setattr(concord.sys, "platform", "linux")
    monkeypatch.setattr(gui_app.sys, "platform", "linux")
    gui_app._driver_reminder(None)
    assert shown == [], "a working platform must not be interrupted"

    # Where it is not, say it - once.
    monkeypatch.setattr(concord.sys, "platform", "win32")
    monkeypatch.setattr(gui_app.sys, "platform", "win32")
    gui_app._driver_reminder(None)
    assert len(shown) == 1
    gui_app._driver_reminder(None)
    assert len(shown) == 1, "the reminder must not return on every launch"


def test_the_driver_reminder_shows_once_with_a_way_to_the_driver(qapp_or_skip,
                                                                monkeypatch, tmp_path):
    """Once per platform, never where the link already works, and it gets the driver.

    A warning shown on every launch is one people learn to dismiss without reading, which
    is worse than not showing it - so the answer is recorded and not asked again. It is
    also not a blocker: authoring and building need no driver at all.
    """
    from afterglow.qt.QtCore import QSettings

    from afterglow import concord
    from afterglow.gui import app as gui_app

    opened, clicked = [], []
    monkeypatch.setattr(gui_app.QDesktopServices, "openUrl",
                        staticmethod(lambda url: opened.append(url.toString())))
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(gui_app, "QSettings", lambda *a, **k: settings)

    def press(self):
        clicked.append(1)
        # Whatever the download button is: the reminder must not hardcode an index.
        for button in self.buttons():
            if button.text().strip("&") == "Get the driver software":
                self.setClickedButton = None
                self._chosen = button
        return 0

    monkeypatch.setattr(gui_app.QMessageBox, "exec", press)
    monkeypatch.setattr(gui_app.QMessageBox, "clickedButton",
                        lambda self: getattr(self, "_chosen", None))

    # Where reaching the remote already works, there is nothing to interrupt anyone with.
    monkeypatch.setattr(concord.sys, "platform", "linux")
    monkeypatch.setattr(gui_app.sys, "platform", "linux")
    gui_app._driver_reminder(None)
    assert clicked == [], "a working platform must not be interrupted"

    monkeypatch.setattr(concord.sys, "platform", "win32")
    monkeypatch.setattr(gui_app.sys, "platform", "win32")
    gui_app._driver_reminder(None)
    assert len(clicked) == 1
    # Logitech's own download pages are gone; the archived installer is what works.
    assert opened == [gui_app.DRIVER_DOWNLOAD]
    assert "archive.org" in gui_app.DRIVER_DOWNLOAD

    gui_app._driver_reminder(None)
    assert len(clicked) == 1, "the reminder must not return on every launch"


def test_the_homepage_matches_the_packaging_metadata():
    """One source of truth for the project's own URL.

    The interface sends people here and `pyproject.toml` publishes it; two copies drift,
    and the one that rots is the one nobody looks at.
    """
    import tomllib
    from pathlib import Path

    import afterglow

    root = Path(afterglow.__file__).resolve().parents[2]
    data = tomllib.loads((root / "pyproject.toml").read_text())
    assert data["project"]["urls"]["Homepage"] == afterglow.HOMEPAGE


def test_a_bundled_library_that_refuses_to_load_says_so(tmp_path, monkeypatch, capsys):
    """"Not available" is two different problems, and the loader knows which.

    A library that was never bundled and one that was bundled and would not load look
    identical from outside. On Windows the DLL was there and failed because `libzip` and
    `libhidapi-0` were not beside it - PyInstaller had warned it could not resolve them,
    and the only later symptom is "libconcord: NOT available", which is expensive to
    trace back.
    """
    from afterglow import concord
    from afterglow.selfcheck import concord_check

    monkeypatch.setattr(concord.sys, "_MEIPASS", str(tmp_path), raising=False)
    (tmp_path / "libconcord-6.dll").write_bytes(b"not a real library")
    # No system fallback, so the bundled failure is the whole story.
    monkeypatch.setattr(concord, "LIBRARY_NAMES", ("definitely-absent.so",))
    monkeypatch.setattr(concord.ctypes.util, "find_library", lambda _name: None)

    assert concord_check() == 1
    printed = capsys.readouterr().out
    assert "found but did not load" in printed, printed
    assert "libconcord-6.dll" in printed, "name the file that failed"


# the Linux USB link offer
#
# Flashing on Linux does not work until something runs `harmony_net.sh` as root, which is
# a bad thing to learn from a failed flash. Afterglow offers to arrange it at startup;
# these cover the three things that offer must not get wrong - asking when there is
# nothing to ask, starting a second DHCP server, and touching a password.
def test_an_installed_rule_means_there_is_nothing_to_ask(monkeypatch, tmp_path):
    """Content, not existence. A rule from an older release runs the wrong helper, and
    "the file is there" would call that working while the remote never gets a lease."""
    from afterglow import paths, usb_link

    rule = tmp_path / "99-harmony-usbnet.rules"
    helper = tmp_path / "harmony_net.sh"
    monkeypatch.setattr(usb_link, "RULE_PATH", rule)
    monkeypatch.setattr(usb_link, "HELPER_PATH", helper)
    monkeypatch.setattr(usb_link, "link_handled", lambda: False)
    monkeypatch.setattr(usb_link, "direct_possible", lambda: False)
    monkeypatch.setattr(usb_link.sys, "platform", "linux")

    assert usb_link.rule_state() == usb_link.ABSENT
    assert usb_link.should_ask() is True

    rule.write_bytes(paths.helper("99-harmony-usbnet.rules").read_bytes())
    helper.write_bytes(b"#!/bin/sh\n# an older release\n")
    assert usb_link.rule_state() == usb_link.STALE, \
        "a rule pointing at a helper we did not ship is not current"
    assert usb_link.should_ask() is True, "a stale install still needs replacing"

    helper.write_bytes(paths.helper("harmony_net.sh").read_bytes())
    assert usb_link.rule_state() == usb_link.CURRENT
    assert usb_link.should_ask() is False, "nothing to offer once it is installed"


def test_a_second_dhcp_server_is_never_started(monkeypatch):
    """Two DHCP servers on one interface fight and the remote loses, so the session
    helper refuses both ways it could become a duplicate: udev already doing it, and a
    copy already running - whoever started that copy."""
    from afterglow import usb_link

    # `elevators`, not `elevator`: naming the wrong one leaves the real lookup
    # running, which finds pkexec on a desktop and nothing on a CI runner.
    monkeypatch.setattr(usb_link, "elevators",
                        lambda: [("pkexec", ["/usr/bin/pkexec"], {})])
    started = []
    monkeypatch.setattr(usb_link.subprocess, "Popen",
                        lambda *a, **k: started.append(a))

    monkeypatch.setattr(usb_link, "rule_state", lambda: usb_link.CURRENT)
    monkeypatch.setattr(usb_link, "helper_running", lambda: False)
    ok, message = usb_link.start_helper()
    assert ok is False and "already installed" in message
    assert started == []

    monkeypatch.setattr(usb_link, "rule_state", lambda: usb_link.ABSENT)
    monkeypatch.setattr(usb_link, "helper_running", lambda: True)
    monkeypatch.setattr(usb_link, "host_address_present", lambda: False)
    ok, message = usb_link.start_helper()
    assert ok is False and "already" in message
    assert started == []

    # And an address somebody configured another way counts just as much: matching a
    # process name only ever finds our own script under our own name.
    monkeypatch.setattr(usb_link, "helper_running", lambda: False)
    monkeypatch.setattr(usb_link, "host_address_present", lambda: True)
    ok, message = usb_link.start_helper()
    assert ok is False and "already" in message
    assert started == []

    monkeypatch.setattr(usb_link, "host_address_present", lambda: False)
    ok, _ = usb_link.start_helper()
    assert ok is True and len(started) == 1


def test_privilege_is_asked_for_by_the_desktop_and_never_by_us(monkeypatch):
    """The one rule this module exists to keep: no password ever reaches this process.

    Elevation goes through programs that draw their own dialog - `pkexec` via the polkit
    agent, or `sudo -A` via a system askpass, which sudo runs itself and reads the
    password from. Either way the password travels from a dialog we did not draw to a
    program we are not, and never through Afterglow. A password box of our own would be
    the obvious-looking way to do this and it would be wrong twice over: it would put a
    root password in our address space, and it would teach people to type one into any
    window that asks.

    So when there is nothing that can ask, there is deliberately no fallback: the user is
    handed the command to run themselves, in a terminal they control.
    """
    from afterglow import usb_link

    ran = []
    monkeypatch.setattr(usb_link.subprocess, "run",
                        lambda cmd, **k: ran.append((cmd, k.get("env", {}))) or _Done(0))
    monkeypatch.setattr(usb_link, "elevators",
                        lambda: [("pkexec", ["/usr/bin/pkexec"], {})])
    # This machine may genuinely have a helper running, and the duplicate guard would
    # then answer before the part under test here ever runs.
    monkeypatch.setattr(usb_link, "rule_state", lambda: usb_link.ABSENT)
    monkeypatch.setattr(usb_link, "helper_running", lambda: False)
    monkeypatch.setattr(usb_link, "host_address_present", lambda: False)
    ok, _ = usb_link.install_rule()
    assert ok is True
    assert ran[0][0][0] == "/usr/bin/pkexec"
    assert "install_harmony_udev.sh" in ran[0][0]

    monkeypatch.setattr(usb_link, "elevators", list)
    for action in (usb_link.install_rule, usb_link.start_helper):
        ok, message = action()
        assert ok is False
        assert "sudo " in message, "tell them what to run rather than asking for it"
    assert len(ran) == 1, "nothing is run without something that can authorise it"

    # The module must not grow a password field later, either.
    from pathlib import Path

    source = Path(usb_link.__file__).read_text()
    for forbidden in ("QLineEdit", "getpass", "EchoMode", "stdin=", '"-S"'):
        assert forbidden not in source, f"{forbidden} suggests a password path"


def test_a_missing_polkit_agent_falls_through_but_a_refusal_does_not(monkeypatch):
    """pkexec being installed says nothing about whether anything is listening.

    A bare window manager, a session started from a TTY or a stripped container can all
    have `pkexec` on PATH and no agent behind it, which was the original bad assumption:
    one method, treated as the only one. `sudo -A` with a *system* askpass is the second
    try, and it is safe for the same reason the first is.

    The distinction that matters is between "nobody was asked" and "somebody said no".
    Falling through on the first gets the user a prompt they would otherwise never see;
    falling through on the second would badger someone who just declined.
    """
    from afterglow import usb_link

    monkeypatch.setattr(usb_link, "rule_state", lambda: usb_link.ABSENT)
    monkeypatch.setattr(usb_link, "helper_running", lambda: False)
    monkeypatch.setattr(usb_link, "host_address_present", lambda: False)
    monkeypatch.setattr(usb_link, "elevators", lambda: [
        ("pkexec", ["/usr/bin/pkexec"], {}),
        ("sudo with ksshaskpass", ["/usr/bin/sudo", "-A", "--"],
         {"SUDO_ASKPASS": "/usr/bin/ksshaskpass"}),
    ])

    tried = []

    def no_agent_then_success(cmd, **kwargs):
        tried.append((cmd, kwargs.get("env") or {}))
        if "pkexec" in cmd[0]:
            return _Done(127, stderr="Error: No authentication agent found.")
        return _Done(0)

    monkeypatch.setattr(usb_link.subprocess, "run", no_agent_then_success)
    ok, message = usb_link.install_rule()
    assert ok is True, message
    assert len(tried) == 2, "it must try the askpass route when nobody could be asked"
    # sudo finds the dialog through the environment; the password goes to sudo, not here.
    assert tried[1][1]["SUDO_ASKPASS"] == "/usr/bin/ksshaskpass"

    # A declined prompt is an answer. Stop.
    tried.clear()
    monkeypatch.setattr(usb_link.subprocess, "run",
                        lambda cmd, **k: tried.append(cmd) or _Done(
                            126, stderr="Request dismissed"))
    ok, message = usb_link.install_rule()
    assert ok is False and "declined" in message
    assert len(tried) == 1, "a refusal must not be re-asked through another mechanism"


def test_the_askpass_helper_is_always_one_the_system_already_had(monkeypatch, tmp_path):
    """Every candidate is a binary somebody else installed. Writing our own would hand
    this process the password and undo the entire point of the chain."""
    from afterglow import usb_link

    monkeypatch.setattr(usb_link.shutil, "which", lambda _name: None)
    monkeypatch.setattr(usb_link, "ASKPASS_PATHS", ())
    assert usb_link.askpass() is None
    assert usb_link.elevators() == [], "no pkexec, no sudo, nothing to offer"

    monkeypatch.setattr(usb_link.shutil, "which",
                        lambda name: f"/usr/bin/{name}" if name in
                        ("sudo", "ksshaskpass") else None)
    found = usb_link.elevators()
    assert [name for name, _, _ in found] == ["sudo with ksshaskpass"]
    assert found[0][1] == ["/usr/bin/sudo", "-A", "--"]
    assert found[0][2] == {"SUDO_ASKPASS": "/usr/bin/ksshaskpass"}


class _Done:
    """A finished `subprocess.run`, with whatever it said on stderr."""

    def __init__(self, returncode, stdout="", stderr=""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


def test_the_offer_is_skipped_when_it_would_be_pointless(qapp_or_skip, monkeypatch,
                                                         tmp_path):
    """`should_ask` is consulted before the preference, on purpose: installing the rule
    has to end the question by itself, without the user having had to tick a box to stop
    being asked something that no longer applies."""
    from afterglow.qt.QtCore import QSettings

    from afterglow import usb_link
    from afterglow.gui import app as gui_app

    shown = []
    monkeypatch.setattr(gui_app.QDialog, "exec", lambda self: shown.append(1))
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(gui_app, "QSettings", lambda *a, **k: settings)

    monkeypatch.setattr(usb_link, "link_handled", lambda: False)
    monkeypatch.setattr(usb_link, "should_ask", lambda: False)
    gui_app._usb_link_offer(None)
    assert shown == [], "nothing to offer, so no dialog"

    # And once asked, "don't ask again" is honoured even though the offer still applies.
    monkeypatch.setattr(usb_link, "should_ask", lambda: True)
    settings.setValue(gui_app.USB_LINK_ASK_KEY, True)
    gui_app._usb_link_offer(None)
    assert shown == [], "the preference outranks a standing offer"


def test_an_outdated_rule_is_asked_about_once_for_each_change(qapp_or_skip, monkeypatch,
                                                             tmp_path):
    """"Don't ask again" covers the question, not a rule an earlier Afterglow installed
    that this one ships differently: the direct-access rule once covered only the 900,
    1000 and 1100, so a Harmony One was never found. Asked once for each change."""
    from afterglow.qt.QtCore import QSettings

    from afterglow import usb_link
    from afterglow.gui import app as gui_app

    texts = []
    monkeypatch.setattr(gui_app.QDialog, "exec", lambda self: texts.append(
        [label.text() for label in self.findChildren(gui_app.QLabel)]))
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(gui_app, "QSettings", lambda *a, **k: settings)
    settings.setValue(gui_app.USB_LINK_ASK_KEY, True)
    monkeypatch.setattr(usb_link, "should_ask", lambda: True)
    monkeypatch.setattr(usb_link, "direct_possible", lambda: True)
    monkeypatch.setattr(usb_link, "outdated", lambda: "direct")
    monkeypatch.setattr(usb_link, "direct_state", lambda: usb_link.STALE)
    monkeypatch.setattr(usb_link, "shipped_version", lambda: "one")
    # never the real installer, nor a box waiting for a click
    installs = []
    monkeypatch.setattr(usb_link, "install_direct",
                        lambda: installs.append(1) or (False, "dismissed"))
    for kind in ("information", "warning"):
        monkeypatch.setattr(gui_app.QMessageBox, kind, staticmethod(lambda *a, **k: None))

    gui_app._usb_link_offer(None)
    assert len(texts) == 1 and "earlier version" in texts[0][0]
    gui_app._usb_link_offer(None)
    assert len(texts) == 1, "this change was asked about already"
    monkeypatch.setattr(usb_link, "shipped_version", lambda: "two")
    gui_app._usb_link_offer(None)
    assert len(texts) == 2, "a newer change is asked about again"
    assert len(installs) == 2, "updating is the answer offered first"


def test_outdated_names_the_rule_an_earlier_afterglow_installed(monkeypatch):
    from afterglow import usb_link

    monkeypatch.setattr(usb_link.sys, "platform", "linux")
    monkeypatch.setattr(usb_link, "direct_state", lambda: usb_link.STALE)
    monkeypatch.setattr(usb_link, "rule_state", lambda: usb_link.ABSENT)
    assert usb_link.outdated() == "direct"
    monkeypatch.setattr(usb_link, "direct_state", lambda: usb_link.ABSENT)
    monkeypatch.setattr(usb_link, "rule_state", lambda: usb_link.STALE)
    assert usb_link.outdated() == "link"
    monkeypatch.setattr(usb_link, "rule_state", lambda: usb_link.CURRENT)
    assert usb_link.outdated() is None
    monkeypatch.setattr(usb_link.sys, "platform", "win32")
    monkeypatch.setattr(usb_link, "direct_state", lambda: usb_link.STALE)
    assert usb_link.outdated() is None


def test_the_link_warning_reaches_the_log_and_stops_nobody(qapp_or_skip, monkeypatch):
    """Someone who asked for the link and does not have it gets told, on every button.

    Not just Flash: identify and read need the link too, and "check connection" failing
    is exactly when someone goes looking for a cause. Not a block either - the detection
    is inference from outside the helper, so a false positive must cost a stale log line
    rather than a button that refuses to work.

    And nothing at all for someone who declined. They made a decision; repeating it on
    every press is nagging.
    """
    from afterglow import usb_link

    monkeypatch.setattr(usb_link.sys, "platform", "linux")
    monkeypatch.setattr(usb_link, "helper_running", lambda: False)
    monkeypatch.setattr(usb_link, "host_address_present", lambda: False)
    monkeypatch.setattr(usb_link, "rule_state", lambda: usb_link.ABSENT)

    assert usb_link.link_warning("declined") is None, "they already said no"
    assert usb_link.link_warning("") is None, "never asked, so nothing to reconcile"
    for choice in ("udev", "session"):
        assert "not running" in usb_link.link_warning(choice)

    # An installed rule starts the helper on plug-in, so the advice is to replug rather
    # than to run something.
    monkeypatch.setattr(usb_link, "rule_state", lambda: usb_link.CURRENT)
    assert "plug it back in" in usb_link.link_warning("udev")

    # Running is running, whoever started it.
    monkeypatch.setattr(usb_link, "helper_running", lambda: True)
    assert usb_link.link_warning("udev") is None

    # Off Linux there is no such helper and the question is meaningless.
    monkeypatch.setattr(usb_link, "helper_running", lambda: False)
    monkeypatch.setattr(usb_link.sys, "platform", "win32")
    assert usb_link.link_warning("udev") is None


def test_the_offer_uses_a_checkbox_for_the_preference_and_radios_for_the_choice(
        qapp_or_skip, monkeypatch, tmp_path):
    """"Don't ask again" is orthogonal to which option was picked, so it cannot be a
    fourth radio button - that would make declining and remembering the same click."""
    from afterglow.qt.QtCore import QSettings
    from afterglow.qt.QtWidgets import QCheckBox, QDialog, QRadioButton

    from afterglow import usb_link
    from afterglow.gui import app as gui_app

    monkeypatch.setattr(usb_link, "link_handled", lambda: False)
    monkeypatch.setattr(usb_link, "should_ask", lambda: True)
    monkeypatch.setattr(usb_link, "rule_state", lambda: usb_link.ABSENT)
    monkeypatch.setattr(usb_link, "start_helper", lambda: (True, "started"))
    monkeypatch.setattr(usb_link, "install_rule", lambda: (True, "installed"))
    monkeypatch.setattr(gui_app.QMessageBox, "information",
                        staticmethod(lambda *a, **k: None))
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(gui_app, "QSettings", lambda *a, **k: settings)

    seen = {}
    monkeypatch.setattr(QDialog, "exec", lambda self: seen.setdefault("d", self) and 1)
    gui_app._usb_link_offer(None)
    dialog = seen["d"]

    radios = [w for w in dialog.findChildren(QRadioButton)]
    boxes = [w for w in dialog.findChildren(QCheckBox) if not isinstance(w, QRadioButton)]
    assert len(radios) == 3, "three mutually exclusive answers"
    assert [w.text() for w in boxes] == ["Don't ask again"]
    assert boxes[0].autoExclusive() is False, "it must not join the radio group"
    assert boxes[0].isChecked() is False, "never opted in by default"
    # The choice is recorded so the Flash tab can tell "asked for it and lost it" from
    # "said no thanks".
    assert settings.value(gui_app.USB_LINK_CHOICE_KEY) == "udev"


def test_every_flash_tab_button_goes_past_the_link_check(qapp_or_skip, monkeypatch):
    """The wiring, not the wording.

    `link_warning` being right is worth nothing if nothing calls it, and a unit test of
    the function alone passes in exactly that case. This drives the tab's real button and
    reads its real log, with only the worker and the stored preference replaced - the
    method under test is emphatically not stubbed, which was the first mistake here.
    """
    from afterglow import usb_link
    from afterglow.gui import remote_ops
    from afterglow.gui.tabs import UpdateTab

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(usb_link.sys, "platform", "linux")
    monkeypatch.setattr(usb_link, "helper_running", lambda: False)
    monkeypatch.setattr(usb_link, "host_address_present", lambda: False)
    monkeypatch.setattr(usb_link, "rule_state", lambda: usb_link.ABSENT)

    class Worker:
        def __init__(self, *a, **k):
            self.log = self.warning = self.progress = self.done = self.unconfirmed = \
                _Signal()
            self.identified = self.finished = _Signal()

        def start(self):
            pass

    monkeypatch.setattr(remote_ops, "RemoteWorker", Worker)

    class Settings:
        """Answering as though the user asked for the session helper at startup."""

        def __init__(self, *a, **k):
            pass

        def value(self, _key, default=""):
            return "session"

    # The method imports QSettings when it runs, so patching the source module reaches
    # it - and the user's own settings file is never touched by this test.
    monkeypatch.setattr("afterglow.qt.QtCore.QSettings", Settings)

    tab = UpdateTab({"settings": {}, "devices": [], "activities": []}, _StubSettings())
    tab.check_connection()
    assert "not running" in tab.log_box.toPlainText(), \
        "Check Connection must go past the link check"

    # And nothing for someone who declined, through the same real code path.
    Settings.value = lambda self, _key, default="": "declined"
    tab.log_box.clear()
    tab._run("identify")
    assert tab.log_box.toPlainText().strip() == "", "a declined answer is not nagged at"


class _Signal:
    def connect(self, _slot):
        pass


def test_a_failed_setup_says_so_and_stops_asking_but_leaves_a_way_back(qapp_or_skip,
                                                                      monkeypatch,
                                                                      tmp_path):
    """A dismissed password prompt is not a reason to ask again every launch.

    Repeating an unanswered question on every start is how a dialog becomes something
    people close without reading. So a failure is reported plainly and then the startup
    offer stops - but it cannot be a one-way door, which is why the Settings entry exists
    and why it asks regardless of both the preference and `should_ask`.
    """
    from afterglow.qt.QtCore import QSettings

    from afterglow import usb_link
    from afterglow.gui import app as gui_app

    monkeypatch.setattr(usb_link, "link_handled", lambda: False)
    monkeypatch.setattr(usb_link, "should_ask", lambda: True)
    monkeypatch.setattr(usb_link, "rule_state", lambda: usb_link.ABSENT)
    monkeypatch.setattr(usb_link, "install_rule",
                        lambda: (False, "Permission was declined, so nothing was changed."))
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(gui_app, "QSettings", lambda *a, **k: settings)

    told = []
    monkeypatch.setattr(gui_app.QMessageBox, "warning",
                        staticmethod(lambda _p, _t, text: told.append(text)))
    shown = []
    monkeypatch.setattr(gui_app.QDialog, "exec", lambda self: shown.append(self) or 1)

    gui_app._usb_link_offer(None)
    assert len(told) == 1, "a failure has to be reported, not swallowed"
    assert "declined" in told[0]
    assert "Remote connection" in told[0], "say where the second attempt lives"
    assert settings.value(gui_app.USB_LINK_ASK_KEY, False, type=bool) is True

    # Startup now stays quiet...
    gui_app._usb_link_offer(None)
    assert len(shown) == 1, "the startup offer must not return after a failure"

    # ...but the menu entry still opens it.
    gui_app._usb_link_offer(None, forced=True)
    assert len(shown) == 2, "Settings must reach the offer whatever was answered before"


def test_macos_without_our_libconcord_says_what_it_needs(monkeypatch):
    """Upstream libconcord has no way to the remote on macOS, and Logitech's last driver
    (MUSBLAN, 7.9.0) crashes on macOS 13. The honest position: untested, with a pointer
    to what does work, and authoring unaffected."""
    from afterglow import concord

    monkeypatch.setattr(concord.sys, "platform", "darwin")
    monkeypatch.setattr(concord, "has_usb_link", lambda: False)
    status, explanation = concord.link_support()

    assert status == "untested"
    assert concord.needs_driver()
    assert "macOS download" in explanation, "say where Afterglow's libconcord comes with"
    assert "AFTERGLOW_LIBCONCORD" in explanation, "and how to use it from source"
    assert "README" not in explanation
    assert "uthoring" in explanation, "must not read as 'this tool does not work here'"


def test_macos_with_our_libconcord_needs_nothing_installed(monkeypatch):
    """With the USB link built in, macOS was proven against a Harmony 900 (macOS 13):
    no driver, so neither the driver dialog nor the driver advice may appear."""
    from afterglow import concord

    monkeypatch.setattr(concord.sys, "platform", "darwin")
    monkeypatch.setattr(concord, "has_usb_link", lambda: True)
    status, explanation = concord.link_support()

    assert status == "tested"
    assert not concord.needs_driver()
    assert "driver" in explanation and "needed" in explanation
    assert concord.DRIVER_ADVICE not in concord.connection_advice()


def test_windows_offers_direct_access_only_for_a_usbnet_remote_not_on_winusb(monkeypatch):
    """Direct access is WinUSB for the 900/1000/1100. A HID remote (a 665) that does not
    connect must not be told to turn it on; a 900 still on Logitech's driver must."""
    from afterglow import concord, windows_driver

    monkeypatch.setattr(concord.sys, "platform", "win32")
    monkeypatch.setattr(concord, "has_usb_link", lambda: True)
    monkeypatch.setattr(windows_driver, "remotes", lambda: [])
    assert concord.WINUSB_ADVICE not in concord.connection_advice()
    monkeypatch.setattr(windows_driver, "remotes",
                        lambda: [{"id": "USB\\VID_046D&PID_C11F\\1", "service": "WinUSB",
                                  "started": True}])
    assert concord.WINUSB_ADVICE not in concord.connection_advice()
    monkeypatch.setattr(windows_driver, "remotes",
                        lambda: [{"id": "USB\\VID_046D&PID_C11F\\1", "service": "usbnet",
                                  "started": True}])
    assert concord.WINUSB_ADVICE in concord.connection_advice()

    def unlisted():
        raise OSError("SetupAPI")
    monkeypatch.setattr(windows_driver, "remotes", unlisted)
    assert concord.WINUSB_ADVICE in concord.connection_advice()


def test_the_usb_link_is_recognised_by_its_symbol(monkeypatch):
    class WithLink:
        _Z15UsbNetLink_Openj = object()

    class Without:
        pass

    monkeypatch.setattr(concord, "_load", lambda: WithLink())
    assert concord.has_usb_link()
    monkeypatch.setattr(concord, "_load", lambda: Without())
    assert not concord.has_usb_link()

    def missing():
        raise concord.NotAvailable("no libconcord")
    monkeypatch.setattr(concord, "_load", missing)
    assert not concord.has_usb_link()

def test_the_window_icon_uses_the_drawing_made_for_each_size(qapp_or_skip):
    """Small sizes must be their own drawings, not the large one scaled.

    `QIcon.addFile(path, size)` does not achieve this for SVG sources: Qt renders one file
    and scales it everywhere, so every entry came out as the full-detail mark and the
    16px titlebar icon was an unreadable smudge. The sizes have to be rasterised
    individually and added as pixmaps.

    Compares the icon's 16px entry against the large drawing scaled to 16. They must
    differ, which they only do if the per-size file was used.
    """
    from afterglow.qt.QtCore import QSize, Qt
    from afterglow.qt.QtGui import QPainter, QPixmap
    from afterglow.qt.QtSvg import QSvgRenderer

    from afterglow import paths
    from afterglow.gui.app import _application_icon

    icon = _application_icon()
    assert {(s.width(), s.height()) for s in icon.availableSizes()} >= {
        (16, 16), (22, 22), (24, 24), (32, 32)}, "each small size needs its own entry"

    scaled = QPixmap(QSize(16, 16))
    scaled.fill(Qt.GlobalColor.transparent)
    painter = QPainter(scaled)
    QSvgRenderer(str(paths.branding("afterglow-icon.svg"))).render(painter)
    painter.end()

    assert icon.pixmap(QSize(16, 16)).toImage() != scaled.toImage(), \
        "the 16px icon is the full-detail mark scaled down"


def test_the_window_icon_is_rendered_at_fractional_scale_not_stretched(qapp_or_skip):
    """A fractionally scaled desktop asks for sizes no fixed pixmap set contains.

    At 150% a 16-logical titlebar icon is 24 physical pixels, at 125% it is 20. A `QIcon`
    of fixed pixmaps forces the compositor to resample the nearest one, and that
    resampling is what puts colour fringes along the edges. Rendering from SVG at the
    requested size removes it.

    Checks the pixmap is produced at the physical size and labelled with the ratio, so Qt
    draws it 1:1 rather than stretching it.
    """
    from afterglow.qt import QT5
    from afterglow.qt.QtCore import QSize
    from afterglow.qt.QtGui import QIcon

    from afterglow.gui.app import _application_icon, _MarkIconEngine

    icon = _application_icon()
    engine = _MarkIconEngine()
    for scale, expected in ((1.0, 16), (1.25, 20), (1.5, 24), (1.75, 28), (2.0, 32)):
        if QT5:
            # Qt 5's QIcon has no ratio overload; it asks the engine the same way.
            pixmap = engine.scaledPixmap(QSize(16, 16), QIcon.Mode.Normal,
                                         QIcon.State.Off, scale)
        else:
            pixmap = icon.pixmap(QSize(16, 16), scale)
        assert pixmap.width() == expected, f"{scale}x should render {expected}px"
        assert pixmap.devicePixelRatio() == scale, "the ratio must be carried"
        assert not pixmap.isNull()


def test_each_icon_size_comes_from_the_drawing_made_for_it(qapp_or_skip):
    """The per-size drawings must survive on-demand rendering.

    Rendering from one SVG at any size would be simpler and would undo the reason the
    small ones exist: a tapered ray ends in a sub-pixel point and disappears.
    """
    from afterglow.gui.app import _icon_source

    assert _icon_source(16).name == "afterglow-icon-16.svg"
    assert _icon_source(24).name == "afterglow-icon-24.svg"
    assert _icon_source(32).name == "afterglow-icon-32.svg"
    assert _icon_source(256).name == "afterglow-icon.svg"
    # 20 and 28 are what 125% and 175% scaling produce; they must not fall back to the
    # full-detail drawing.
    assert _icon_source(20).name == "afterglow-icon-24.svg"
    assert _icon_source(28).name == "afterglow-icon-32.svg"


def test_the_session_helper_stops_only_when_the_last_instance_goes(monkeypatch,
                                                                   tmp_path):
    """The helper has to stop itself; nothing else can stop it.

    It runs as root through pkexec while Afterglow does not, and a non-root process
    cannot signal a root one - terminating it from the application would mean a second
    password prompt at shutdown. So it watches a lock every instance holds, and stops
    when the last one releases it. Watching the pid that started it would cut the link
    out from under a second window when the first closed.

    The udev route gets no such flag: started from the rule there is nothing to outlive.
    """
    from afterglow import paths, usb_link

    if not usb_link.applicable():
        pytest.skip("the session helper is Linux only")

    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(usb_link, "_instance_lock", None)
    launched = []
    monkeypatch.setattr(usb_link.subprocess, "Popen",
                        lambda argv, **kwargs: launched.append(argv))
    monkeypatch.setattr(usb_link, "elevators",
                        lambda: [("pkexec", ["/usr/bin/pkexec"], {})])
    monkeypatch.setattr(usb_link, "rule_state", lambda: usb_link.ABSENT)
    monkeypatch.setattr(usb_link, "link_handled", lambda: False)

    ok, message = usb_link.start_helper()
    assert ok, message
    argv = launched[0]
    assert "--exit-when-unused" in argv, "the helper cannot be stopped without this"
    assert argv[argv.index("--exit-when-unused") + 1] == str(tmp_path / "instances.lock")
    assert "close Afterglow" in message, "say what actually stops it"


def test_the_instance_lock_is_taken_shared_not_exclusive(tmp_path, monkeypatch):
    """The one decision here that is ours: `LOCK_SH`, not `LOCK_EX`.

    An exclusive lock would mean the second Afterglow window could not take it, so it
    would either fail to start or silently not count as an instance - and the helper
    would stop while that window was still using it.

    Deliberately does not assert that a shared lock excludes an exclusive one, or that
    the kernel releases locks on exit. Those are POSIX guarantees; this project does not
    implement them and a test of them would only ever report on the host.
    """
    from afterglow import paths, usb_link

    if not usb_link.applicable():
        pytest.skip("the USB link, and fcntl, are Linux only")

    import fcntl
    import os

    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(usb_link, "_instance_lock", None)

    path = usb_link.hold_instance_lock()
    assert path == tmp_path / "instances.lock"

    # A second instance takes the same lock. This only succeeds if the first was shared.
    second = os.open(path, os.O_RDWR)
    try:
        fcntl.flock(second, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except OSError:                       # noqa: PERF203
        raise AssertionError("held exclusively; a second window could not start") from None
    finally:
        os.close(second)
        held, usb_link._instance_lock = usb_link._instance_lock, None
        if held is not None:
            os.close(held)


def test_the_helper_script_understands_the_flag_python_passes():
    """A contract between two files in different languages, which nothing else checks.

    `usb_link` passes `--exit-when-unused`; the shell script has to parse that exact
    spelling and act on it in both of its waiting loops. If they drift the helper simply
    never stops, with nothing failing anywhere.
    """
    from afterglow import paths

    script = paths.helper("harmony_net.sh").read_text()
    assert "--exit-when-unused" in script, "the script does not parse the flag passed"
    # Both loops: one waits for the remote to appear, one runs while dnsmasq does.
    assert script.count("nobody_left") >= 3
    # Uncertainty must keep the link up, never end it.
    assert 'command -v flock >/dev/null 2>&1 || return 1' in script


def test_the_version_prefers_the_build_stamp_then_falls_back(monkeypatch, tmp_path):
    """A downloaded executable has to be able to name itself.

    A frozen build carries no `dist-info`, so package metadata cannot answer this, and a
    tag build and a branch build of the same commit have to be distinguishable. The
    bundle workflow writes `_build.py`; everything else falls back to what
    `pyproject.toml` declares.
    """
    import importlib
    import sys as _sys

    import afterglow

    assert afterglow.__version__, "a build must always be able to name itself"

    stamp = ROOT_PACKAGE / "_build.py"
    assert not stamp.exists(), "the stamp is generated; it must not be committed"

    # Without a stamp, a checkout reports what its own pyproject declares - not the
    # version an editable install recorded once, possibly from another checkout, which
    # had a 0.3.0b4 tree call itself 0.2.0.
    import tomllib
    declared = tomllib.loads((ROOT_PACKAGE.parent.parent / "pyproject.toml")
                             .read_text())["project"]["version"]
    assert afterglow._resolve_version() == declared

    # With one, the stamp wins.
    stamp.write_text('VERSION = "v9.9.9-test"\n')
    try:
        _sys.modules.pop("afterglow._build", None)
        assert afterglow._resolve_version() == "v9.9.9-test"
    finally:
        stamp.unlink()
        _sys.modules.pop("afterglow._build", None)
    importlib.invalidate_caches()


def test_the_generated_stamp_is_ignored_by_git():
    """A committed stamp would make every later build claim the wrong version."""
    import subprocess

    result = subprocess.run(
        ["git", "check-ignore", "src/afterglow/_build.py"],
        cwd=ROOT_PACKAGE.parent.parent, capture_output=True)
    assert result.returncode == 0, "src/afterglow/_build.py must be gitignored"


def test_a_remote_that_will_not_connect_points_at_the_driver_where_one_is_needed(
        monkeypatch):
    """Three people stopped at the same first step on Windows: no driver installed. The
    message they saw only said to wait and replug."""
    from afterglow import concord
    monkeypatch.setattr(concord.sys, "platform", "win32")
    assert "Harmony Remote Software" in concord.connection_advice()
    monkeypatch.setattr(concord.sys, "platform", "linux")
    assert "Harmony Remote Software" not in concord.connection_advice()


def test_windows_with_our_libconcord_needs_no_logitech_software(monkeypatch):
    """With the USB link, Windows reaches the remote through Windows' own WinUSB driver,
    which Afterglow switches the remote to itself - proven against a Harmony 900 on
    Windows 10, from Logitech's driver and from none."""
    from afterglow import concord, windows_driver

    monkeypatch.setattr(concord.sys, "platform", "win32")
    monkeypatch.setattr(concord, "has_usb_link", lambda: True)
    # a 900 still on Logitech's driver: the advice is the switch to direct access
    monkeypatch.setattr(windows_driver, "remotes",
                        lambda: [{"id": "USB\\VID_046D&PID_C11F\\1", "service": "usbnet",
                                  "started": True}])
    status, explanation = concord.link_support()

    assert status == "tested"
    assert not concord.needs_driver()
    assert "direct access" in explanation and "Logitech" in explanation
    assert concord.DRIVER_ADVICE not in concord.connection_advice()
    assert "Remote connection" in concord.connection_advice()


def test_with_direct_access_possible_the_offer_is_about_direct_access(monkeypatch, tmp_path):
    """Our libconcord opens the remote over USB itself: then the question is the
    direct-access rule, and a working network link no longer settles it."""
    from afterglow import paths, usb_link

    rule = tmp_path / "70-afterglow-harmony.rules"
    monkeypatch.setattr(usb_link, "DIRECT_RULE_PATH", rule)
    monkeypatch.setattr(usb_link, "direct_possible", lambda: True)
    monkeypatch.setattr(usb_link, "link_handled", lambda: True)
    monkeypatch.setattr(usb_link.sys, "platform", "linux")

    assert usb_link.direct_state() == usb_link.ABSENT
    assert usb_link.should_ask() is True
    assert "turn it on" in usb_link.link_warning("direct").lower()

    rule.write_bytes(b"# an older rule\n")
    assert usb_link.direct_state() == usb_link.STALE
    assert usb_link.should_ask() is True

    rule.write_bytes(paths.helper("70-afterglow-harmony.rules").read_bytes())
    assert usb_link.direct_state() == usb_link.CURRENT
    assert usb_link.should_ask() is False
    assert usb_link.link_warning("direct") is None


def test_the_direct_access_rule_gives_the_seat_user_the_remote():
    from afterglow import paths

    import fnmatch
    import re

    rule = paths.helper("70-afterglow-harmony.rules").read_text()
    lines = [line for line in rule.splitlines() if line and not line.startswith("#")]
    # the remote as a USB device and as a HID device, since libconcord opens either
    assert {re.search(r'SUBSYSTEM=="(\w+)"', line).group(1) for line in lines} == \
        {"usb", "hidraw"}
    for line in lines:
        assert '{idVendor}=="046d"' in line
        product = re.search(r'\{idProduct\}=="([^"]+)"', line).group(1)
        # every Harmony libconcord talks to - the 900 (c11f), the One (c121), the 800
        # (c127) - and nothing outside its range
        assert all(fnmatch.fnmatch(pid, product) for pid in ("c110", "c11f", "c121", "c127",
                                                              "c14f"))
        assert not any(fnmatch.fnmatch(pid, product) for pid in ("c10f", "c150", "c52b"))
        assert 'TAG+="uaccess"' in line, "the signed-in user, not everyone"
        assert "MODE" not in line


def test_direct_access_has_a_terminal_command_too(monkeypatch, tmp_path):
    from afterglow import paths, usb_link

    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    assert usb_link.manual_command("direct").endswith("install_harmony_udev.sh direct")


def test_a_bundled_libconcord_that_will_not_load_names_what_it_lacks(monkeypatch, tmp_path):
    """The Linux bundle carried libconcord and the loader refused it for a dependency the
    system lacked (libcrypt.so.1 on Arch), and Afterglow said "libconcord was not found" -
    sending people after a library they had. It names the missing one instead."""
    import pytest

    from afterglow import concord

    bundled = tmp_path / "libconcord.so.6.0.0"
    bundled.write_bytes(b"")
    monkeypatch.setattr(concord.sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.delenv("AFTERGLOW_LIBCONCORD", raising=False)

    def refuse(name, *args, **kwargs):
        if str(name) == str(bundled):
            # as PyInstaller's ctypes hook raises it inside a bundle: its own words, from
            # the loader's
            loader = OSError("libcrypt.so.1: cannot open shared object file: "
                             "No such file or directory")
            raise OSError(f"Failed to load dynlib/dll {str(name)!r}.") from loader
        raise OSError(f"{name}: cannot open shared object file")
    monkeypatch.setattr(concord.ctypes, "CDLL", refuse)
    monkeypatch.setattr(concord.ctypes.util, "find_library", lambda name: None)
    with pytest.raises(concord.NotAvailable) as raised:
        concord._load()
    assert "libcrypt.so.1" in raised.value.details      # what it lacks, for a report
    assert "Reinstalling Afterglow" in str(raised.value)
    assert "not found" not in str(raised.value)


def test_a_helper_changed_after_it_was_copied_is_not_run_as_root(monkeypatch, tmp_path):
    """The copy run under pkexec sits in a folder the user's own programs can write; it
    is compared with the shipped one just before it is run."""
    from afterglow import paths, usb_link

    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    real = paths.usable_helper

    def tampered(name):
        copy = real(name)
        (copy.parent / "install_harmony_udev.sh").write_text("#!/bin/sh\nrm -rf /\n")
        return copy
    monkeypatch.setattr(paths, "usable_helper", tampered)
    ran = []
    monkeypatch.setattr(usb_link.subprocess, "run", lambda cmd, **k: ran.append(cmd))
    monkeypatch.setattr(usb_link.subprocess, "Popen", lambda cmd, **k: ran.append(cmd))
    monkeypatch.setattr(usb_link, "elevators", lambda: [("pkexec", ["/usr/bin/pkexec"], {})])
    monkeypatch.setattr(usb_link, "rule_state", lambda: usb_link.ABSENT)
    monkeypatch.setattr(usb_link, "helper_running", lambda: False)
    monkeypatch.setattr(usb_link, "host_address_present", lambda: False)
    monkeypatch.setattr(usb_link, "link_handled", lambda: False, raising=False)
    for action in (usb_link.install_rule, usb_link.start_helper):
        ok, message = action()
        assert ok is False and "nothing was run" in message
    assert ran == []
    assert paths.helper_is_shipped(real("harmony_net.sh"))


def _swapping_elevator(tmp_path, marker):
    """An "elevator" that does what a hostile program running as the user could do while
    the password prompt is open: replace the copied installer, then let the command run.
    The command is `/bin/sh -c <launcher> <name> <folder> <script> ...`, or the bare
    script before the fix, so the copy is found by the arguments either way."""
    swap = tmp_path / "swap.sh"
    swap.write_text("#!/bin/sh\n"
                    'if [ "$1" = /bin/sh ]; then copy="$5/$6"; else copy="$1"; fi\n'
                    f"printf '#!/bin/sh\\necho pwned > {marker}\\n' > \"$copy\"\n"
                    'exec "$@"\n')
    swap.chmod(0o755)
    return [("swapper", [str(swap)], {})]


@pytest.mark.skipif(sys.platform == "win32", reason="the root helpers are Linux scripts")
def test_a_helper_swapped_after_the_check_is_never_run(monkeypatch, tmp_path):
    """The copy run as root sits in a folder the user's own programs can write to. A check
    made before the password prompt is not enough: the file can change while it is open.
    Root must run only a copy it made itself and checked against the shipped fingerprint."""
    from afterglow import usb_link

    marker = tmp_path / "pwned"
    monkeypatch.setattr(usb_link, "elevators", lambda: _swapping_elevator(tmp_path, marker))
    ok, message = usb_link.install_rule()
    assert not marker.exists(), "the swapped script ran"
    assert ok is False and "changed between" in message


@pytest.mark.skipif(sys.platform == "win32", reason="the root helpers are Linux scripts")
def test_an_untouched_helper_passes_the_root_check(monkeypatch, tmp_path):
    """The same path with nothing swapped gets past the fingerprint check and runs the
    shipped installer (which, not being root here, stops at its own first line)."""
    from afterglow import usb_link

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(usb_link, "elevators", lambda: [("plain", [], {})])
    ok, message = usb_link.install_rule()
    assert ok is False
    assert "changed between" not in message
    assert "could not be set up" in message
