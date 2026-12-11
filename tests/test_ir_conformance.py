"""The same signals through every remote and back: what the remote sends for a tap and
what it repeats while the key is held, compared with what the signal's definition says.

Each remote is tested against the definition, not against itself, so one that sends a
held key once, repeats a send-once key, or drops the frames a press must repeat shows
up here and not at a tester's appliance. What a remote stores is played back as that
remote plays it:

- Harmony 900: the command's Code run through the native IR program it selects
  (ir_vm); what one more replay adds is what it repeats. Its firmware runs a Code's
  hold stage at least once, so a tap of a code with its own press frame sends one hold
  frame after it - as every Logitech code does; that is the 900's, and expected;
- Harmony 1100: its press sequence, and the part of its hold sequence after the repeat
  point;
- One, 650, 700 and the 5xx: the waveform read back - its intro is the press, its
  repeat section what it repeats, as their firmware plays a key.

A difference the remote cannot help, or one not fixed yet, is listed in KNOWN with its
reason; a new difference fails, and so does an entry that no longer differs.
"""
from __future__ import annotations

import contextlib
import io
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from afterglow import ezhex, importer, ir_protocol, ir_signal

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.slow

# A space this long ends a frame. The longest space inside a frame is a header's (4.5 ms);
# the shortest between frames a Sony 20-bit's (about 10 ms).
FRAME_GAP_US = 8_000

# One per protocol family the library ships (test_ir_source_coverage's names map onto
# these), each with a value that is not all zeros, and two recordings: one with no
# repeat section (sent once) and one with an intro and a repeat.
PROTOCOLS = {
    "Nec1": ("nec1", {"address": 0x04, "command": 0x08}),
    "Nec1Toshiba": ("nec1-toshiba", {"address": 0x40, "command": 0x12}),
    "Nec2": ("nec2", {"address": 0x04, "command": 0x09}),
    "NecExt": ("nec-ext", {"address_low": 0x86, "address_high": 0x05, "command": 0x14}),
    "Nec2Ext": ("nec2-ext", {"address_low": 0x86, "address_high": 0x05, "command": 0x15}),
    "Samsung32": ("samsung32", {"address": 0x07, "command": 0x02}),
    "Sony12": ("sony12", {"code": 0x0815}),
    "Sony15": ("sony15", {"code": 0x1A15}),
    "Sony20": ("sony20", {"code": 0x0B815}),
    "Rc5": ("rc5-13", {"code": 0x140C}),
    "Rc6Mce": ("rc6-mce", {"code": 0x000F040C}),
    "Jvc16": ("jvc16", {"code": 0xC5E8}),
}
ONCE = [3400, -1700, 430, -1290, 430, -430, 860, -430, 430, -1290, 430, -30000]
INTRO = [9000, -4500, 560, -1690, 560, -560, 560, -1690, 560, -40000]
REPEAT = [9000, -2250, 560, -96000]


def signals() -> dict:
    out = {name: ir_signal.protocol_signal(protocol, dict(parameters))
           for name, (protocol, parameters) in PROTOCOLS.items()}
    # a code its device sends once however long the key is held (a discrete power key,
    # as a 900's stage-2-only Code is read)
    once = ir_signal.protocol_signal("nec1", {"address": 0x04, "command": 0x40})
    once["transmission"] = {"press": [{"frame": "press"}], "hold": [], "release": []}
    out["SentOnce"] = once
    # a code whose tap must send two repeat frames after its press (hold_minimum)
    twice = ir_signal.protocol_signal("nec1", {"address": 0x04, "command": 0x41})
    twice["transmission"] = {"press": [{"frame": "press"}], "hold": [{"frame": "repeat"}],
                             "release": [], "hold_minimum": 2}
    out["HoldMinimum"] = twice
    out["RecordedOnce"] = ir_signal.waveform(ONCE, carrier_hz=36000)
    held = ir_signal.waveform(INTRO + REPEAT, carrier_hz=38000)
    held["sections"] = {"intro_pulses": len(INTRO), "repeat_pulses": len(REPEAT)}
    out["RecordedHeld"] = held
    return out


# A Sony device whose database entry says a press is at least five frames
# (pressMinRepeats), as Logitech's 900s send Sony.
PRESS_MINIMUM = 5


def household() -> dict:
    sent = signals()
    tv = {"schema": "afterglow-project-device/1", "id": "1", "label": "TV",
          "type": "Television", "mfr": "", "model": "",
          "commands": [[name, name, "", "", None] for name in sent],
          "signals": sent, "power_cmd": "Nec1"}
    amp = {"schema": "afterglow-project-device/1", "id": "2", "label": "Receiver",
           "type": "Amplifier", "mfr": "", "model": "", "press_minimum": PRESS_MINIMUM,
           "commands": [["SonyMin", "SonyMin", "", "", None]],
           "signals": {"SonyMin": ir_signal.protocol_signal("sony12", {"code": 0x0815})},
           "power_cmd": "SonyMin"}
    return {"devices": [tv, amp], "activities": []}


# -- what the definition says ------------------------------------------------------------

def _frames(pulses) -> list[tuple[int, ...]]:
    """Marks and spaces cut into frames at long spaces, each without its trailing gap;
    leading silence and the gaps themselves are not compared."""
    out, current = [], []
    for pulse in pulses:
        if pulse < 0 and -pulse >= FRAME_GAP_US:
            while current and current[-1] < 0:          # the frame's own last space
                current.pop()
            if current:
                out.append(tuple(current))
            current = []
            continue
        if not current and pulse < 0:
            continue
        if current and (current[-1] > 0) == (pulse > 0):
            current[-1] += pulse
        elif pulse:
            current.append(pulse)
    if current:
        while current and current[-1] < 0:
            current.pop()
        out.append(tuple(current))
    return out


def _counted(occurrences) -> list[dict]:
    return [{key: value for key, value in o.items() if key != "count"}
            for o in occurrences or [] for _ in range(o.get("count", 1))]


def expected(signal: dict, press_minimum: int | None = None, family: str = "") -> dict:
    """{"tap": frames a tap sends, "repeat": frames repeated while held (none for a code
    sent once)}, as the definition says."""
    if signal["kind"] == "waveform":
        pulses = list(signal["pulses_us"])
        sections = signal.get("sections") or {}
        intro = sections.get("intro_pulses")
        if not intro:                                   # no repeat section: sent once
            return {"tap": _frames(pulses), "repeat": []}
        repeat = pulses[intro:intro + sections.get("repeat_pulses", 0)]
        return {"tap": _frames(pulses[:intro]), "repeat": _frames(repeat)}
    spec = ir_protocol.catalog()[signal["protocol"]]
    sequence = signal.get("transmission") or spec.get("transmission") or {}
    press, hold = _counted(sequence.get("press")), _counted(sequence.get("hold"))
    repeated = bool(hold) and len(press) % len(hold) == 0 \
        and press == hold * (len(press) // len(hold))
    if press_minimum and repeated and len(press) // len(hold) < press_minimum:
        signal = {**signal, "transmission": {**sequence, "press": hold * press_minimum}}
    minimum = ir_protocol.hold_minimum(spec, signal.get("transmission"))
    # A toggling code sends its states in turn; which comes first is the remote's.
    taps, repeats, state = [], [], None
    for _ in range(4):
        press, after = ir_protocol.render_transmission(signal, phase="press", state=state)
        hold, _ = ir_protocol.render_transmission(signal, phase="hold", state=after)
        release, _ = ir_protocol.render_transmission(signal, phase="release", state=after)
        press, hold = list(press["pulses_us"]), list(hold["pulses_us"]) if hold else []
        release = list(release["pulses_us"]) if release else []
        tap = _frames(press + hold * minimum + release) if hold else _frames(press + release)
        if tap in taps:
            break
        taps.append(tap)
        repeats.append(_frames(hold))                   # nothing to repeat: sent once
        state = after
    return {"tap": taps[0], "repeat": repeats[0],
            "alternatives": {"tap": taps, "repeat": repeats}}


# -- what each remote sends --------------------------------------------------------------

def _build(remote, tmp_path):
    from afterglow.build_service import ConfigBuildService
    project = household()
    out = tmp_path / f"{remote}.ezhex"
    project["settings"] = {"remote": remote, "out_file": str(out)}
    with contextlib.redirect_stdout(io.StringIO()):
        ConfigBuildService(ROOT, lambda _m: None).build(project)
        back = importer.import_file(out).project
    return out, back


def _sent_by_900(path, back, tmp_path) -> dict:
    from afterglow.backends.harmony_pk import ir_vm, irproto
    tree = tmp_path / "tree"
    with contextlib.redirect_stdout(io.StringIO()):
        ezhex.unpack(str(path), str(tree))
    payload = irproto.read_payload(str(tree / "userconfig" / "IrProto.bin"))
    out = {}
    for command in ET.parse(tree / "userconfig" / "UserConfiguration.xml").iter("Command"):
        name, code = command.findtext("Name"), command.findtext("Data/Code")
        # protocol -1: a recording, kept in SsIr.bin and played as recorded
        if (command.findtext("Data/Protocol") or "-1").strip() == "-1" or not code:
            continue

        def run(replays, code=code.strip()):
            return _frames(ir_vm.simulate_transmission(
                payload, code, held_replays=replays).pulses_us)
        # what one more replay adds, once past any minimum
        longer, shorter = run(11), run(10)
        added = len(longer) - len(shorter)
        tail = 0
        while tail < len(shorter) and longer[-1 - tail] == shorter[-1 - tail]:
            tail += 1
        tail = min(tail, len(shorter))
        repeat = longer[len(longer) - tail - added:len(longer) - tail] if added else []
        out[name] = {"tap": run(0), "repeat": repeat}
    for device in back["devices"]:
        for name, signal in device["signals"].items():
            if name not in out and signal.get("kind") == "waveform":
                out[name] = expected(signal)
    return out


def _sent_by_1100(back) -> dict:
    from afterglow.backends.harmony_pk import ssir_sequence
    out = {}

    def pulses(words):
        return [p for segment in ssir_sequence.Variant(tuple(words), None).segments()
                for p in segment + [-FRAME_GAP_US]]
    for device in back["devices"]:
        for name, signal in device["signals"].items():
            native = signal["native"]["harmony-pk"]
            press = ssir_sequence.Sequence.from_native(native["press"]).variants[0]
            hold = ssir_sequence.Sequence.from_native(
                native.get("hold") or native["press"]).variants[0]
            repeat = [] if hold.repeat_at is None else \
                _frames(pulses(hold.shared_repeat or hold.words[hold.repeat_at:]))
            out[name] = {"tap": _frames(pulses(press.words)), "repeat": repeat}
    return out


def _sent_by_gspm(back) -> dict:
    return {name: expected(signal)             # the remote plays what it stores
            for device in back["devices"] for name, signal in device["signals"].items()}


FAMILIES = {"harmony-900": "900", "harmony-1100": "1100", "harmony-one": "gspm",
            "harmony-650": "gspm", "harmony-700": "gspm", "harmony-515": "gspm",
            "harmony-555": "gspm", "harmony-xbox360": "gspm"}

GSPM_REMOTES = ("harmony-one", "harmony-650", "harmony-700", "harmony-515", "harmony-555",
                "harmony-xbox360")

# (remote, command, "tap" | "repeat"): reason.
KNOWN: dict[tuple[str, str, str], str] = {
    **{("harmony-900", name, "tap"): "the 900 runs a Code's hold stage once on a tap "
       "(ir_vm, as it runs a Logitech NEC Code), so a tap sends one repeat frame after "
       "the press" for name in ("Nec1", "NecExt", "Nec2", "Nec2Ext", "Samsung32", "Jvc16")},
    **{("harmony-900", "RecordedHeld", how): "the 900 keeps one fixed waveform per "
       "recording (SsIr.bin): a recording with an intro and a repeat is left out of the "
       "build" for how in ("tap", "repeat")},
    ("harmony-1100", "RecordedOnce", "repeat"): "the 1100 repeats a recording with no "
    "repeat section while held; One, 650, 700 and 5xx send it once (decision pending)",
    **{("harmony-1100", "RecordedHeld", how): "second sweep (harmony-pk): the 1100 plays a "
       "recording's intro and repeat as one press and loops both" for how in ("tap",
                                                                            "repeat")},
    **{(remote, "SonyMin", "tap"): "a device's press_minimum is not applied by this "
       "remote's lowering (third sweep, key lifecycle)" for remote in GSPM_REMOTES},
}


def _close(a: tuple, b: tuple) -> bool:
    """One frame: the same marks and spaces, each within 6% or 40 us - the coarsest
    remote's step (the 900's measured program timings, a GSPM carrier cycle)."""
    return len(a) == len(b) and all(
        (x > 0) == (y > 0) and abs(abs(x) - abs(y)) <= max(40, abs(x) * 6 // 100)
        for x, y in zip(a, b))


def _same(want: list, got: list) -> bool:
    return len(want) == len(got) and all(_close(a, b) for a, b in zip(want, got))


def _any(wanted: list, got: list) -> bool:
    return any(_same(want, got) for want in wanted)


@pytest.fixture(scope="module")
def sent(tmp_path_factory):
    out = {}
    for remote, family in FAMILIES.items():
        tmp = tmp_path_factory.mktemp(remote)
        path, back = _build(remote, tmp)
        out[remote] = (_sent_by_900(path, back, tmp) if family == "900"
                       else _sent_by_1100(back) if family == "1100"
                       else _sent_by_gspm(back))
    return out


def _cases():
    names = [*signals(), "SonyMin"]
    return [(remote, name, how) for remote in FAMILIES for name in names
            for how in ("tap", "repeat")]


@pytest.mark.parametrize("remote, name, how", _cases())
def test_a_command_is_sent_as_its_definition_says(sent, remote, name, how):
    project = household()
    device = next(d for d in project["devices"] if name in d["signals"])
    said = expected(device["signals"][name], device.get("press_minimum"), FAMILIES[remote])
    want = said[how]
    wanted = (said.get("alternatives") or {}).get(how) or [want]
    # a remote that shows names short gives this one back cut ("Nec1Toshi..")
    found = sent[remote].get(name) or next(
        (value for key, value in sent[remote].items()
         if key.endswith("..") and name.startswith(key[:-2])), {})
    got = found.get(how)
    known = KNOWN.get((remote, name, how))
    if known:
        assert not (got is not None and _any(wanted, got)), \
            f"{remote} {name} {how} now matches: take it off KNOWN ({known})"
        return
    assert got is not None, f"{remote} does not send {name}"
    assert _any(wanted, got), (
        f"{remote} {name} {how}: {len(got)} frame(s) "
        f"{[len(f) for f in got]} where the definition says {len(want)} "
        f"{[len(f) for f in want]}")


# -- a step held for a time ------------------------------------------------------------

FIVE_XX = ["harmony-515", "harmony-555", "harmony-xbox360"]


@pytest.mark.parametrize("remote", [
    pytest.param(remote, marks=pytest.mark.xfail(strict=True, reason="#23")) for remote in FIVE_XX])
def test_a_held_step_sends_for_as_long_as_it_is_held(remote):
    """An activity's step held for a second sends the press and then the repeat frame
    for that second, as Logitech's 5xx configurations write it (a count of sends). A
    protocol command was counted from pulses it does not have and sent once (#23)."""
    from afterglow import paths, project_devices
    from afterglow.backends.harmony_555 import generate
    project = household()
    project["settings"] = {"remote": remote}
    project["activities"] = [{
        "id": "1", "label": "Watch", "type": "VirtualTelevisionN", "display": "1",
        "control": "1", "volume": "2",
        "enter": [["command", "1", "Nec1", "Hold", 1000]]}]
    project_devices.normalise_project(project)
    image, _payload = generate.build_fitting(
        project, paths.scaffolds("harmony-555"), (0, 0, 0, 0, 0, 2026))
    [count] = [count for (_command, count) in image.held]
    press, after = ir_protocol.render_transmission(signals()["Nec1"], phase="press")
    hold, _ = ir_protocol.render_transmission(signals()["Nec1"], phase="hold", state=after)
    press_ms = sum(map(abs, press["pulses_us"])) / 1000
    frame_ms = sum(map(abs, hold["pulses_us"])) / 1000
    assert abs(press_ms + frame_ms * (count - 1) - 1000) <= frame_ms / 2
