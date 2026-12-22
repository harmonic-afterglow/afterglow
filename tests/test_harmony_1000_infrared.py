"""What a Harmony 1000 sends for a tap, a held key and a step it takes by itself
(backends/harmony_1000/devices.py, importing.py).

The remote plays a stored sequence and, where it has a part to repeat, goes on with it for
as long as the key is down - and for a moment longer when nothing has told it to stop. The
firmware in the emulator showed both faults these pin: a rebuilt Logitech configuration
sent its whole code again and again while a key was held, and a start's power toggle twice
(afterglow-research/cognac-emu/STATUS.md)."""
import importlib.util
from pathlib import Path

import pytest

from afterglow import ir_protocol, ir_signal, remotes
from afterglow.backends.harmony_1000 import (activities, capacity, config, devices, generate,
                                             importing, ssir_sequence)
from afterglow.backends.harmony_1000 import model as M

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("tg", ROOT / "tests" /
                                               "test_harmony_1000_generate.py")
tg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tg)
PROFILE = remotes.get("harmony-1000")
CODES = {"nec1": {"address": 4}, "nec2-ext": {"address_low": 0x34, "address_high": 0x12},
         "samsung32": {"address": 7}, "sony12": {}, "rc5-13": {}}


def code(protocol, command=8):
    said = {"command": command} if CODES[protocol] else {"code": 0x340 + command}
    return ir_signal.protocol_signal(protocol, {**CODES[protocol], **said})


def stored(signal):
    """The sequence a key plays for ``signal``."""
    project = {"devices": [{"id": "d", "label": "D", "commands": [["A", "A", "", "", None]],
                            "signals": {"A": signal}}]}
    [device], skipped = devices.lower(project)
    assert skipped == []
    return device.sequences[0]


def plain(signal, frames=("press",)):
    """What a remote with no sections of its own keeps of a code: a recording."""
    pulses, state, carrier = [], None, None
    for phase in frames:
        rendered, state = ir_protocol.render_transmission(signal, phase=phase, state=state)
        pulses, carrier = pulses + list(rendered["pulses_us"]), rendered["carrier_hz"]
    return ir_signal.waveform(pulses, carrier_hz=carrier, name="recorded")


def mixed():
    """A television of codes of every kind: repeated whole, by a short frame, with a
    toggle, and one sent once."""
    project = tg.project("en")
    signals = project["devices"][0]["signals"]
    for name, protocol, command in (("Menu", "rc5-13", 3), ("Select", "samsung32", 4),
                                    ("ChannelUp", "sony12", 5), ("Teletext", "nec2-ext", 6),
                                    ("PowerOn", "rc5-13", 7), ("InputHdmi1", "samsung32", 8)):
        signals[name] = code(protocol, command=command)
    once = plain(code("nec1", command=99))
    signals["Red"] = {**once, "sections": {"intro_pulses": len(once["pulses_us"]),
                                           "repeat_pulses": 0}}
    return project


@pytest.mark.parametrize("protocol", sorted(CODES))
def test_a_held_key_repeats_what_the_protocol_repeats(protocol):
    signal = code(protocol)
    hold, _state = ir_protocol.render_transmission(signal, phase="hold")
    _silence, press, repeat = importing._played(stored(signal))
    assert sum(map(abs, repeat)) == sum(map(abs, hold["pulses_us"]))
    if protocol == "nec1":
        assert len(repeat) == 4 < len(press)        # "still held", not the code again


def test_an_import_keeps_what_a_held_key_repeats_and_the_toggle():
    """Only the first frame was read, so a build sent the whole code while a key was held,
    and an RC5 command never turned its toggle over."""
    first, _ = generate.build(mixed(), directory=tg.SCAFFOLD)
    project = importing.Reader(first).project()
    [tv] = [d for d in project["devices"] if d["label"] == "Living Room TV"]
    menu = tv["signals"]["Menu"]
    assert menu["alternate"]["pulses_us"] != menu["pulses_us"]
    channel = tv["signals"]["VolumeUp"]["sections"]
    assert channel["repeat_pulses"] == 4
    assert tv["signals"]["Red"]["sections"]["repeat_pulses"] == 0
    again, skipped = generate.build(project, directory=tg.SCAFFOLD)
    assert skipped == []

    def played(data):
        return [sorted((importing._pulses(sequence, n) for sequence in device
                        for n in range(len(sequence.variants))), key=repr)
                for device in importing.Reader(data).sequences]
    assert played(again) == played(first)
    assert importing.Reader(again).project() == project


def test_a_command_read_twice_is_one_command():
    """Its second sequence, the one a start sends, is not another command: read as one,
    a project grew by a power and an input command each time it was built and read."""
    project = importing.Reader(generate.build(tg.project(), directory=tg.SCAFFOLD)[0]).project()
    assert [len(device["commands"]) for device in project["devices"]] == \
        [len(tg.TV), len(tg.AMP)]


def test_a_recording_of_a_code_and_its_still_held_frame_repeats_that_frame():
    """What an earlier import kept of a 1000's own command, and what a learned key is: a
    code and NEC's "still held", with nothing to say which part repeats."""
    signal = plain(code("nec1"), ("press", "hold"))
    _silence, press, repeat = importing._played(stored(signal))
    assert list(press) == signal["pulses_us"] and list(repeat) == signal["pulses_us"][-4:]


def test_a_recording_of_one_whole_frame_repeats_the_frame():
    signal = plain(code("nec2-ext"))
    _silence, press, repeat = importing._played(stored(signal))
    assert press == repeat == tuple(signal["pulses_us"])


def test_a_recording_that_ends_on_a_mark_leaves_a_pause_before_it_repeats():
    signal = plain(code("nec2-ext"))
    signal["pulses_us"].pop()
    _silence, press, repeat = importing._played(stored(signal))
    assert press == repeat and press[-1] == -devices.RELEASE_GAP_US


def test_a_recording_of_a_toggling_code_turns_its_toggle_over():
    signal = plain(code("rc5-13"), ("press", "hold", "hold"))
    sequence = stored(signal)
    assert len(sequence.variants) == 2
    _silence, press, repeat = importing._pulses(sequence)
    assert list(press) == signal["pulses_us"] and len(press) == 3 * len(repeat)
    assert importing._pulses(sequence, 1)[1] != press


def singles_of(configuration):
    """{(device, sequence)} of those with nothing to repeat."""
    return {(d, s) for d, row in enumerate(ssir_sequence.parse(
        configuration.get("data/SsIr.bin"))) for s, sequence in enumerate(row)
        if not importing._played(sequence)[2]}


def by_itself(configuration):
    """Every sequence the remote sends by itself: in a device's states, and in what an
    activity does as it starts and stops."""
    out = set()
    context = configuration.user_configuration()
    for value in M.walk(context):
        if M.is_a(value, "state.StateVariable"):
            for action in importing._transitions(value).values():
                out |= set(tg.sends(action))
    for activity in tg.activities(configuration):
        for part in activity.external[:3]:
            out |= set(tg.sends(part)) if part is not None else set()
    for name in configuration.menus():
        if "_Synchronize_" in name:
            out |= set(tg.sends(configuration.menu(name)))
    return out


def test_whatever_the_remote_sends_by_itself_goes_out_once():
    """A start's power, inputs and steps, Off, and Help's presses."""
    project = tg.project("en")
    project["activities"][0]["enter"] += [["command", "tv", "Green"], ["number", "tv", "12"]]
    project["activities"][0]["leave"] = [["command", "tv", "Menu"]]
    project["devices"][1]["inputs"] = []
    project["devices"][1]["input_cycle"] = {"next": "InputCd", "values": ["DVD", "CD"]}
    configuration = config.read(generate.build(project, directory=tg.SCAFFOLD)[0])
    alone = by_itself(configuration)
    assert len(alone) == 11                  # 5 + 3 of the TV's, 3 of the receiver's
    assert alone <= singles_of(configuration)


def test_a_key_or_button_of_one_command_can_be_held_and_a_sequence_s_steps_cannot():
    project = tg.project("en")
    project["activities"][0]["hard_macros"] = {
        "Select": [["command", "tv", "Select"]],
        "PrevChannel": [["command", "tv", "Red"], ["command", "tv", "Green"]]}
    configuration = config.read(generate.build(project, directory=tg.SCAFFOLD)[0])
    keys = {M.event(M.binding(b)[0])[0]: tg.sends(M.binding(b)[1])
            for b in M.binding_list(tg.activities(configuration)[0].external[3])}
    singles = singles_of(configuration)
    assert not set(keys["ButtonClick_Select"]) & singles
    assert len(keys["ButtonClick_PrevChannel"]) == 2
    assert set(keys["ButtonClick_PrevChannel"]) <= singles


# -- a command held for a time inside a macro --

def test_a_step_held_for_a_time_sends_the_code_and_then_its_repeats():
    signal = code("nec1")
    [variant] = devices.held_sequence(signal, 2000, 500).variants
    assert variant.repeat_at is None and variant.shared_repeat is None
    silence, sent, _none = importing._pulses(ssir_sequence.Sequence((), (variant,)))
    press, _s = ir_protocol.render_transmission(signal, phase="press")
    hold, _s = ir_protocol.render_transmission(signal, phase="hold")
    assert silence == 500
    times = importing._times(sent, tuple(press["pulses_us"]), tuple(hold["pulses_us"]))
    assert times == 18                                # 108 ms each, after a first of 108
    assert 2_000_000 <= sum(map(abs, sent)) < 2_000_000 + 108_000


def test_a_code_let_go_with_a_frame_of_its_own_ends_a_hold_with_it():
    """Microsoft's keyboard says that a key was let go: it comes last, once."""
    library = ir_protocol.catalog()
    keyboard = dict(library["nec1"], id="keyboard")
    keyboard["transmission"] = {"press": [{"frame": "press"}], "hold": [{"frame": "press"}],
                                "release": [{"frame": "repeat"}]}
    library = {**library, "keyboard": keyboard}
    signal = {**code("nec1"), "protocol": "keyboard"}
    [variant] = devices.held_sequence(signal, 1000, 500, library).variants
    sent = list(importing._pulses(ssir_sequence.Sequence((), (variant,)))[1])
    release, _s = ir_protocol.render_transmission(signal, phase="release", library=library)
    press, _s = ir_protocol.render_transmission(signal, phase="press", library=library)
    ending = list(release["pulses_us"])
    assert sent[-len(ending):] == ending
    assert sent[:-len(ending)] == press["pulses_us"] * (
        (len(sent) - len(ending)) // len(press["pulses_us"]))


@pytest.mark.parametrize("held", [300, 1500, 2000, 10000])
def test_a_held_step_comes_back_as_it_was_asked_for(held):
    project = mixed()
    project["activities"][0]["hard_macros"] = {"PrevChannel": [
        ["command", "tv", "Green", "Press", held], ["command", "tv", "Red"],
        ["command", "tv", "Menu", "Press", held]]}
    project["activities"][0]["enter"].append(["command", "amp", "Mute", "Hold", held])
    project["activities"][0]["soft_buttons"] = [
        {"label": "Long", "macro": [["command", "tv", "Select", "Press", held]]}]
    data, skipped = generate.build(project, directory=tg.SCAFFOLD)
    assert skipped == []
    watch = importing.Reader(data).project()["activities"][0]
    assert watch["hard_macros"]["PrevChannel"] == [
        ["command", "living-room-tv", "Green", "Press", held],
        ["command", "living-room-tv", "Red"],
        ["command", "living-room-tv", "Menu", "Press", held]]
    assert ["command", "receiver", "Mute", "Press", held] in watch["enter"]
    [button] = [entry for _group, entries in watch["screen_groups"] for entry in entries
                if entry["label"] == "Long"]
    assert button["macro"] == [["command", "living-room-tv", "Select", "Press", held]]


def test_an_input_that_holds_a_key_is_built_and_read():
    project = tg.project("en")
    project["devices"][0]["inputs"][0] = [
        "HDMI 1", [{"command": "InputHdmi1", "hold_ms": 1000}, "Select"]]
    data, skipped = generate.build(project, directory=tg.SCAFFOLD)
    assert skipped == []
    [tv] = [d for d in importing.Reader(data).project()["devices"]
            if d["label"] == "Living Room TV"]
    assert tv["inputs"][0][1] == [{"command": "InputHdmi1", "hold_ms": 1000}, "Select"]


def test_every_sequence_a_device_takes_is_counted():
    """A command sent by itself and each length a macro holds one for are sequences of
    their own, and a device can have 256."""
    project = mixed()
    project["activities"][0]["hard_macros"] = {"PrevChannel": [
        ["command", "tv", "Green", "Press", 500], ["command", "tv", "Green", "Press", 1500],
        ["command", "tv", "Green"], ["command", "amp", "Mute"]]}
    data, _ = generate.build(project, directory=tg.SCAFFOLD)
    made = [len(row) for row in ssir_sequence.parse(config.read(data).get("data/SsIr.bin"))]
    rows = [row.used for row in capacity.counts(project, PROFILE)
            if row.key == "commands_per_device"]
    assert rows == made
    lowered, _skipped = devices.lower(project)
    activities.plan(project, lowered, PROFILE)
    assert [len(device.sequences) for device in lowered] == made


# -- against the configurations Logitech wrote --

CONFIGS = ROOT / "configs"
if not CONFIGS.is_dir():
    CONFIGS = ROOT.parent / "configs"
REAL = sorted(CONFIGS.glob("1000/*/Config.EzHex"))


@pytest.mark.parametrize("path", REAL, ids=lambda p: p.parent.name)
def test_a_logitech_configuration_sends_the_same_once_it_is_built_again(path):
    """Every command of every device: the silence before it, the press and what it
    repeats, of the sequence a key plays and of the one the remote sends by itself."""
    original = importing.Reader(path.read_bytes())
    rebuilt = importing.Reader(generate.build(original.project(), directory=tg.SCAFFOLD)[0])

    def played(reader, every):
        return sorted(({(importing._pulses(sequence, n)) for sequence in row
                        for n in range(len(sequence.variants))
                        if every or importing._played(sequence)[2]}
                       for row in reader.sequences), key=lambda row: repr(sorted(row)))
    assert played(rebuilt, False) == played(original, False)
    for theirs in played(original, True):
        assert any(theirs <= ours for ours in played(rebuilt, True))
    # what a device's digits, starts and inputs are is read, not every sequence stored twice
    assert [len(device["spec"]["commands"]) for device in rebuilt.devices] == \
        [len(device["spec"]["commands"]) for device in original.devices]
    assert by_itself(rebuilt.config) <= singles_of(rebuilt.config)
    assert by_itself(original.config) <= singles_of(original.config)
