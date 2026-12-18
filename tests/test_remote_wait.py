"""A remote that does not answer: ask for it to be plugged in again, and ask it the moment it is back.

Some remotes - a Monster AV-100 (an 880) so far - take requests only in the moment
after they are plugged in. These drive `concord.Remote.identity` against a scripted
libconcord: what it says, in which order it tries things, and what it leaves alone.
"""
import pytest

from afterglow import concord

SILENT = 1                      # get_identity's "Unknown error": nothing came back


class Library:
    """libconcord, scripted: get_identity answers in turn, the remote comes and goes."""

    def __init__(self, answers, present):
        self.answers = list(answers)
        self.present = list(present)
        self.calls = []

    def get_identity(self, *_a):
        self.calls.append("identify")
        return self.answers.pop(0)

    def lc_remote_present(self):
        # the last state lasts
        return self.present.pop(0) if len(self.present) > 1 else self.present[0]

    def init_concord(self):
        self.calls.append("init")
        return 0

    def deinit_concord(self):
        self.calls.append("deinit")

    def lc_cancel(self, _on):
        pass

    def lc_strerror(self, _err):
        return b"Unknown error"


def _remote(library, monkeypatch, said):
    monkeypatch.setattr(concord.time, "sleep", lambda _s: None)
    monkeypatch.setattr(concord, "REPLUG_HINT_AFTER_S", 3600)
    numbers = {"get_skin": 17, "get_arch": 8, "get_fw_ver_maj": 4, "get_fw_ver_min": 4,
               "get_config_bytes_used": 0, "get_config_bytes_total": 0,
               "is_config_dump_supported": 1, "is_config_update_supported": 1}
    for name, value in numbers.items():
        setattr(library, name, lambda value=value: value)
    for name in ("get_mfg", "get_model", "get_codename"):
        setattr(library, name, lambda: b"")
    remote = concord.Remote.__new__(concord.Remote)
    remote.lib = remote._direct = library
    remote._keep_alive = None
    remote._open = True
    remote.on_wait = said.append
    return remote


def test_a_silent_remote_is_asked_to_be_plugged_in_again(monkeypatch):
    said = []
    # there while libconcord waits, still there when asked, then pulled out, then back
    library = Library([SILENT, 0], present=[True, True, False, True])
    identity = _remote(library, monkeypatch, said).identity()
    assert identity["skin"] == 17
    assert said == [concord.REPLUG_ASK]
    assert library.calls == ["identify", "deinit", "init", "identify"]


def test_a_remote_pulled_out_while_waiting_is_asked_the_moment_it_is_back(monkeypatch):
    """libconcord says the remote is gone; it may be back already."""
    said = []
    library = Library([concord.LC_ERROR_CONNECT, 0], present=[True, True])
    _remote(library, monkeypatch, said).identity()
    assert said == [concord.REPLUG_BACK]


def test_a_remote_not_on_hid_is_not_waited_for(monkeypatch):
    """The USB network remotes (900, 1000, 1100) answer slowly for reasons of their own."""
    said = []
    library = Library([SILENT], present=[False])
    with pytest.raises(concord.RemoteError):
        _remote(library, monkeypatch, said).identity()
    assert said == [] and library.calls == ["identify"]


def test_nothing_waits_without_someone_to_tell(monkeypatch):
    library = Library([SILENT], present=[True])
    remote = _remote(library, monkeypatch, [])
    remote.on_wait = None
    with pytest.raises(concord.RemoteError):
        remote.identity()
    assert library.calls == ["identify"]


def test_cancel_stops_the_wait_for_the_remote(monkeypatch):
    said = []
    library = Library([SILENT, SILENT], present=[True])     # never pulled out
    remote = _remote(library, monkeypatch, said)
    remote.on_wait = lambda text: (said.append(text), text == concord.REPLUG_ASK
                                   and remote.cancel())
    with pytest.raises(concord.Cancelled):
        remote.identity()


def test_a_cancelled_identify_says_so():
    library = Library([concord.LC_ERROR_CANCELLED], present=[True])
    remote = concord.Remote.__new__(concord.Remote)
    remote.lib = remote._direct = library
    remote._keep_alive = None
    with pytest.raises(concord.Cancelled):
        remote.identity()


def test_the_early_word_does_not_ask_anyone_to_unplug():
    """While libconcord is still trying, the early word says only that: a remote pulled
    out mid-request is reported as gone and handled as REPLUG_BACK anyway."""
    assert "unplug" not in concord.REPLUG_HINT.lower()
    assert "unplug it" in concord.REPLUG_ASK
    assert "plug it back in" in concord.REPLUG_BACK.lower()
    assert "unplug it" not in concord.REPLUG_BACK


def test_the_wait_is_repeated_with_the_time_left(monkeypatch):
    """A person who missed the ask is told again every half minute, and when the remote
    has been pulled out the reminder asks only for it back."""
    clock = [0.0]
    said = []
    library = Library([SILENT, 0], present=[True] + [True] * 400 + [False] * 200 + [True])
    remote = _remote(library, monkeypatch, said)
    monkeypatch.setattr(concord.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(concord.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    remote.identity()
    assert said[0] == concord.REPLUG_ASK
    assert said[1] == concord.REPLUG_REMIND_UNPLUG.format(left="2:30")
    assert said[2] == concord.REPLUG_REMIND_UNPLUG.format(left="2:00")
    assert concord.REPLUG_REMIND_PLUG.format(left="1:30") in said
    assert all(text.isascii() for text in said)


def test_nobody_waits_past_the_limit(monkeypatch):
    clock = [0.0]
    library = Library([SILENT], present=[True])            # never pulled out
    remote = _remote(library, monkeypatch, [])
    monkeypatch.setattr(concord.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(concord.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    with pytest.raises(concord.RemoteError, match="3 minutes"):
        remote.identity()


# Nothing on USB when the session begins: wait for a remote to be plugged in.

class Empty(Library):
    """libconcord with no remote attached: init_concord answers in turn, and the library
    has the USB link, so that it reaches a 900, 1000 or 1100 by itself."""

    def __init__(self, inits, present, trace=b""):
        super().__init__([0], present)
        self.inits = list(inits)
        self.trace = trace
        setattr(self, concord.USB_LINK_SYMBOL, lambda *_a: 0)

    def init_concord(self):
        self.calls.append("init")
        return self.inits.pop(0) if len(self.inits) > 1 else self.inits[0]

    def lc_get_trace(self):
        return self.trace


def _session(library, monkeypatch, said, clock=None):
    remote = _remote(library, monkeypatch, said)
    remote._open = False
    remote.cancelled = False
    if clock is not None:
        monkeypatch.setattr(concord.time, "monotonic", lambda: clock[0])
        monkeypatch.setattr(concord.time, "sleep",
                            lambda s: clock.__setitem__(0, clock[0] + s))
    return remote


def test_with_nothing_plugged_in_the_remote_is_waited_for(monkeypatch):
    """A remote that dropped off USB after its last restart: the person is asked to plug
    it in, and it is connected the moment it appears."""
    said = []
    library = Empty([concord.LC_ERROR_CONNECT, 0], present=[False, False, False, True])
    remote = _session(library, monkeypatch, said)
    with remote:
        assert remote._open
    assert said == [concord.PLUG_IN_ASK]
    assert library.calls == ["init", "init", "deinit"]


def test_a_remote_not_on_hid_is_found_by_trying_to_connect(monkeypatch):
    """A 900, 1000 or 1100 is never seen appearing on HID: connecting finds it."""
    clock = [0.0]
    said = []
    library = Empty([concord.LC_ERROR_CONNECT, concord.LC_ERROR_CONNECT, 0], present=[False])
    with _session(library, monkeypatch, said, clock):
        pass
    assert said == [concord.PLUG_IN_ASK]
    assert library.calls == ["init", "init", "init", "deinit"]
    assert clock[0] == pytest.approx(2 * concord.PLUG_IN_RETRY_S, abs=0.5)


def test_a_usbnet_remote_still_coming_up_is_not_asked_to_be_plugged_in(monkeypatch):
    """libconcord came across a 900 on USB that did not connect: it is there, bringing its
    link up or held by another driver, and "plug it in" would be wrong."""
    said = []
    library = Empty([concord.LC_ERROR_CONNECT], present=[False],
                    trace=b"open_device: cannot open the usbnet remote: LIBUSB_ERROR_ACCESS\n")
    with pytest.raises(concord.RemoteError) as caught:
        _session(library, monkeypatch, said).__enter__()
    assert said == [] and library.calls == ["init"]
    assert caught.value.code == concord.LC_ERROR_CONNECT


def test_without_the_usb_link_nothing_is_waited_for(monkeypatch):
    """A libconcord that reaches the 900 only through a network driver cannot tell a 900
    still bringing its link up from no remote at all."""
    said = []
    library = Empty([concord.LC_ERROR_CONNECT], present=[False])
    delattr(library, concord.USB_LINK_SYMBOL)
    with pytest.raises(concord.RemoteError):
        _session(library, monkeypatch, said).__enter__()
    assert said == [] and library.calls == ["init"]


def test_a_remote_on_usb_that_will_not_connect_is_not_waited_for(monkeypatch):
    """Something is plugged in: the wait is for a remote that is not there."""
    said = []
    library = Empty([concord.LC_ERROR_CONNECT], present=[True])
    with pytest.raises(concord.RemoteError):
        _session(library, monkeypatch, said).__enter__()
    assert said == [] and library.calls == ["init"]


def test_nothing_waits_for_a_plug_in_without_someone_to_tell(monkeypatch):
    library = Empty([concord.LC_ERROR_CONNECT], present=[False])
    remote = _session(library, monkeypatch, [])
    remote.on_wait = None
    with pytest.raises(concord.RemoteError):
        remote.__enter__()
    assert library.calls == ["init"]


def test_cancel_stops_the_wait_for_a_plug_in_at_once(monkeypatch):
    clock = [0.0]
    said = []
    library = Empty([concord.LC_ERROR_CONNECT], present=[False])
    remote = _session(library, monkeypatch, said, clock)
    remote.on_wait = lambda text: (said.append(text), remote.cancel())
    with pytest.raises(concord.Cancelled):
        remote.__enter__()
    assert said == [concord.PLUG_IN_ASK]
    assert clock[0] < 1


def test_the_wait_for_a_plug_in_reminds_and_ends_with_advice(monkeypatch):
    clock = [0.0]
    said = []
    library = Empty([concord.LC_ERROR_CONNECT], present=[False])
    monkeypatch.setattr(concord, "connection_advice", lambda: "ADVICE")
    with pytest.raises(concord.RemoteError) as caught:
        _session(library, monkeypatch, said, clock).__enter__()
    assert said[:3] == [concord.PLUG_IN_ASK, concord.PLUG_IN_REMIND.format(left="2:30"),
                        concord.PLUG_IN_REMIND.format(left="2:00")]
    assert str(caught.value) == ("No remote was plugged in within 3 minutes. Nothing was "
                                 "changed.\n\nADVICE")
    assert not isinstance(caught.value, concord.Cancelled)
    # tried every few seconds for a 900, never faster
    assert library.calls.count("init") == pytest.approx(
        1 + concord.REPLUG_WAIT_S / concord.PLUG_IN_RETRY_S, abs=2)


def test_the_plug_in_lines_are_plain_ascii():
    for text in (concord.PLUG_IN_ASK, concord.PLUG_IN_REMIND, concord.PLUG_IN_TIMED_OUT,
                 concord.REPLUG_TIMED_OUT):
        assert text.isascii() and "·" not in text


def test_a_remote_that_appears_and_will_not_open_is_not_hammered(monkeypatch):
    """Seen on HID, refused by the driver for a moment: tried at once, then every few
    seconds, not five times a second."""
    clock = [0.0]
    library = Empty([concord.LC_ERROR_CONNECT] * 3 + [0], present=[False, True])
    with _session(library, monkeypatch, [], clock):
        pass
    assert library.calls == ["init"] * 4 + ["deinit"]
    assert clock[0] == pytest.approx(2 * concord.PLUG_IN_RETRY_S, abs=0.5)
