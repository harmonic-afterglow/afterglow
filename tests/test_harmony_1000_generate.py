"""Building a Harmony 1000 configuration from a project (backends/harmony_1000/generate.py).

A build is read back with the same reader the real configuration round-trips through, and
checked for what the remote does with it: starting an activity sets the device states whose
transitions send the power and input codes, its keys send what its roles route, every lookup
of the running activity has an entry for each, and the words are the project's language.
The same builds were booted in the emulator (afterglow-research/1000-emu); this checks the
objects that behaviour came from.
"""
from pathlib import Path

import pytest

from afterglow import ezhex, remotes
from afterglow.backends.contracts import BuildContext
from afterglow.backends.harmony_1000 import backend, config, generate, jser, ssir_sequence
from afterglow.backends.harmony_1000 import model as M

ROOT = Path(__file__).resolve().parent.parent
SCAFFOLD = ROOT / "src" / "afterglow" / "scaffolds" / "harmony-1000"
TV = ["PowerOn", "PowerOff", "InputHdmi1", "InputHdmi2", "Menu", "DirectionUp", "Select",
      "ChannelUp", "VolumeUp", "Mute", "1", "2", "Teletext", "Red", "Green"]
AMP = ["PowerOn", "PowerOff", "InputDvd", "InputCd", "VolumeUp", "VolumeDown", "Mute"]


def signal(address, command):
    return {"schema": "afterglow-ir-signal/1", "kind": "protocol", "protocol": "nec1",
            "parameters": {"address": address, "command": command}}


def device(did, label, kind, address, names, slots, inputs):
    return {"id": did, "label": label, "type": kind,
            "commands": [[n, n, "", "", slots.get(n)] for n in names],
            "signals": {n: signal(address, i + 1) for i, n in enumerate(names)},
            "power_on_cmd": "PowerOn", "power_off_cmd": "PowerOff", "power_delay": 3000,
            "inputs": [list(pair) for pair in inputs]}


def project(locale="en", extra_activities=0):
    tv_slots = {"Menu": "Menu", "DirectionUp": "DirectionUp", "Select": "Select",
                "ChannelUp": "ChannelUp", "VolumeUp": "VolumeUp", "Mute": "VolumeMute"}
    return {
        "devices": [
            device("tv", "Living Room TV", "Television", 4, TV, tv_slots,
                   [("HDMI 1", "InputHdmi1"), ("HDMI 2", "InputHdmi2")]),
            device("amp", "Receiver", "Amplifier", 7, AMP,
                   {"VolumeUp": "VolumeUp", "VolumeDown": "VolumeDown", "Mute": "VolumeMute"},
                   [("DVD", "InputDvd"), ("CD", "InputCd")]),
        ],
        "activities": [
            {"id": "a1", "label": "Watch TV", "type": "VirtualTelevisionN",
             "display": "tv", "control": "tv", "volume": "amp",
             "input": ["tv", "HDMI 1"], "enter": [["input", "amp", "DVD"]],
             "soft_buttons": [["Teletext", "tv", "Teletext"], ["Red", "tv", "Red"]]},
            {"id": "a2", "label": "Lights / Music", "type": "VirtualGeneric",
             "control": "amp", "volume": "amp", "power_on_devices": ["amp"],
             "enter": [["input", "amp", "CD"]]},
        ] + [{"id": f"x{i}", "label": f"Extra {i}", "control": "tv", "display": "tv"}
             for i in range(extra_activities)],
        "settings": {"locale": locale},
    }


@pytest.fixture(scope="module")
def built():
    data, skipped = generate.build(project(), directory=SCAFFOLD)
    return config.read(data), skipped


def activities(configuration):
    """The Activity each tile of the activity list starts, in order."""
    out = []
    for menu_page in M.walk(configuration.menu(generate.LIST_SCREEN)):
        if M.is_a(menu_page, "menu.model.PageImp"):
            for item in generate.items_of(menu_page.external[5]):
                action = item.values().get("m_action")
                if M.is_a(action, "action.ActionList"):
                    for act in M.action_list(action):
                        if M.action(act).name == "Processor.setMode":
                            out.append(M.action(act).operands[0])
    return out


def sends(value) -> list:
    return [tuple(M.integer_value(o) for o in M.action(a).operands)
            for a in M.walk(value) if M.is_a(a, "action.Action")
            and M.action(a).name == "Infrared.send"]


def test_a_project_builds_a_configuration_the_remote_would_load(built):
    configuration, skipped = built
    assert skipped == []
    assert configuration.problems() == []
    assert configuration.manifest()["Architecture"] == "11"
    # no folder entries: the remote counts every entry under data/menu/ as a screen
    assert not any(name.endswith("/") for name in configuration.names())
    names = set(configuration.menus())
    assert {generate.LIST_SCREEN, "Watch TV_Default", "Lights / Music_Default",
            "SelectDevice_Watch TV", "SelectDevice_PowerOff",
            "SelectDevice_DummyDefaultLocation", "Device_Living Room TV_default",
            "Device_Receiver_default", "SystemOptions_Root",
            "PowerOff_ActivityStopping"} <= names
    context = configuration.user_configuration()
    assert context.values()["m_menuContext"].values()["m_numMenus"] == len(names)
    for name in configuration.names():
        data = configuration.get(name)
        if data[:2] == b"\xac\xed":
            assert jser.write(jser.read(data)) == data, name


def test_every_command_is_one_sequence_in_the_ir_store(built):
    configuration, _ = built
    stored = ssir_sequence.parse(configuration.get("data/SsIr.bin"))
    # the hold form: the press, then the frame NEC repeats while the key is held
    for sequences, names in zip(stored, (TV, AMP)):
        assert all(s.variants[0].repeat_at for s in sequences[:len(names)])
    # and what a start, Off or an input sends once more, with nothing to repeat: power
    # on and off and two inputs of each
    assert [len(sequences) for sequences in stored] == [len(TV) + 4, len(AMP) + 4]
    for sequences, names in zip(stored, (TV, AMP)):
        for single in sequences[len(names):]:
            [variant] = single.variants
            assert variant.repeat_at is None and variant.shared_repeat is None
            assert variant.segments()[0][0] == -500_000


def once(configuration, value) -> list:
    """What an action sends by itself, each a sequence with nothing to repeat, as the
    commands they are: (device, place in its list)."""
    stored = ssir_sequence.parse(configuration.get("data/SsIr.bin"))
    out = []
    for device, number in sends(value):
        frames = [ssir_sequence.first_frame(sequence) for sequence in stored[device]]
        assert stored[device][number].variants[0].repeat_at is None
        assert frames.index(frames[number]) != number
        out.append((device, frames.index(frames[number])))
    return out


def test_device_states_send_what_switches_them(built):
    configuration, _ = built
    states = {M.state_name(s): s for s in
              configuration.user_configuration().values()["m_states"].items}
    power = states["Living_Room_TV_Power"].values()
    assert (power["m_minVal"], power["m_maxVal"]) == (0, 2)
    transitions = dict(zip(*[iter(power["m_transitions"].custom()[1:])] * 2))
    on = transitions["Living_Room_TV_Power::0::1"]
    assert once(configuration, on) == [(0, TV.index("PowerOn"))]
    assert [M.describe(a) for a in M.action_list(on)][1:] == ["Infrared.delay(0, 1)",
                                                             "Infrared.delay(0, 30)"]
    assert once(configuration, transitions["Living_Room_TV_Power::1::0"]) == \
        [(0, TV.index("PowerOff"))]
    inputs = states["Receiver_Input"].values()
    transitions = dict(zip(*[iter(inputs["m_transitions"].custom()[1:])] * 2))
    assert once(configuration, transitions["Receiver_Input::65534::1"]) == \
        [(1, AMP.index("InputCd"))]
    current = states[generate.ACTIVITY_STATE].values()
    assert (current["m_maxVal"], current["m_currentValue"]) == (3, 2)     # Off is 2


def test_an_activity_sets_its_devices_and_binds_the_keys_its_roles_route(built):
    configuration, _ = built
    watch, music = activities(configuration)
    start = [M.describe(a) for a in M.walk(watch.external[0]) if M.is_a(a, "action.Action")]
    assert "State.setValue($Living_Room_TV_Power, 1)" in start
    assert "State.setValue($Receiver_Power, 1)" in start
    assert "State.setValue($Receiver_Input, 0)" in start
    assert "State.setValue($Living_Room_TV_Input, 0)" in start
    assert "State.setValue($CurrentActivityState_0, 0)" in start
    assert "Menu.changeMenu('Watch TV_Default')" in start
    keys = {M.event(M.binding(b)[0])[0]: M.binding(b)[1]
            for b in M.binding_list(watch.external[3])}
    assert sends(keys["ButtonClick_VolumeUp"]) == [(1, AMP.index("VolumeUp"))]
    assert sends(keys["ButtonClick_ChannelUp"]) == [(0, TV.index("ChannelUp"))]
    # Menu is a place on its screens, not a key (test_harmony_1000_screens.py)
    assert "Virtual_ButtonClick_Menu" not in keys
    assert "Menu.changeMenu('SelectDevice_Watch TV')" in M.describe(
        keys["Virtual_ButtonClick_Device"])
    # the other activity switches the television off
    start = [M.describe(a) for a in M.walk(music.external[0]) if M.is_a(a, "action.Action")]
    assert "State.setValue($Living_Room_TV_Power, 0)" in start


def test_the_buttons_and_device_pages_send_their_commands(built):
    configuration, _ = built
    page = configuration.menu("Watch TV_Default")
    held = page.external[8].custom()[1:]
    [screen] = [value for name, value in zip(held[::2], held[1::2])
                if str(name).endswith("_Pushlist")]
    buttons = {_text(item): item for p in generate.items_of(screen.external[3])
               for item in generate.items_of(p.external[5])
               if M.is_a(item.values().get("m_action"), "action.ActionList")}
    assert list(buttons) == ["Menu", "Teletext", "Red"]
    assert sends(buttons["Red"].values()["m_action"]) == [(0, TV.index("Red"))]
    device = configuration.menu("Device_Receiver_default")
    keys = {M.event(M.binding(b)[0])[0]: M.binding(b)[1]
            for b in M.binding_list(device.external[5])}
    assert sends(keys["ButtonClick_VolumeDown"]) == [(1, AMP.index("VolumeDown"))]
    # a key the receiver has nothing on does nothing, rather than the activity's
    assert M.describe(keys["ButtonClick_ChannelUp"]) == "Processor.noop()"


def test_every_lookup_of_the_running_activity_has_each_activity(built):
    configuration, _ = built
    roots = [configuration.user_configuration()] + [configuration.menu(n)
                                                     for n in configuration.menus()]
    tables = 0
    for root in roots:
        for value in M.walk(root):
            if M.is_a(value, "action.Action") and M.action(value).name == "Lookup.fromState" \
                    and M.state_name(M.action(value).operands[1]) == generate.ACTIVITY_STATE:
                entries = {M.integer_value(k): v
                           for k, v in M.lookup_table(M.action(value).operands[0])}
                assert sorted(entries) == [0, 1, 2]
                assert M.describe(entries[0]) == "Menu.changeMenu('Watch TV_Default')"
                assert M.describe(entries[1]) == "Menu.changeMenu('Lights / Music_Default')"
                # Off: back to the activity list
                assert "SelectActivity_DummyDefaultLocation" in M.strings(entries[2])
                tables += 1
            if M.is_a(value, "action.Action") and M.action(value).name == "State.setValue" \
                    and M.state_name(M.action(value).operands[0]) == generate.ACTIVITY_STATE \
                    and root is roots[0]:
                assert M.integer_value(M.action(value).operands[1]) == 2      # Off
    assert tables > 10


def test_the_words_are_the_projects_language():
    def words(locale):
        configuration = config.read(generate.build(project(locale), directory=SCAFFOLD)[0])
        out = set()
        for name in ("SelectDevice_PowerOff", "SystemOptions_Root", "PowerOff_ActivityStopping",
                     "Device_Receiver_default"):
            for value in M.walk(configuration.menu(name)):
                if value.classname.endswith("FontRenderImp"):
                    out.add(str(value.values().get("m_wholeText")))
                for part in value.data:
                    if "m_format" in part.values:
                        out.add(str(part.values["m_format"]))
        return out
    english, portuguese = words("en"), words("pt_PT")
    assert {"Devices", "Slideshow", "%# of %$", "Current Activity"} <= english
    assert {"Dispositivos", "Apresentação de diapositivos", "%# de %$",
            "Actividade actual"} <= portuguese
    assert not any(text.startswith("@") for text in english | portuguese)


def test_long_lists_page_and_names_fit_their_tiles():
    configuration = config.read(generate.build(project(extra_activities=6),
                                               directory=SCAFFOLD)[0])
    listing = configuration.menu(generate.LIST_SCREEN)
    assert len(generate.pages(listing)) == 2
    assert any(item.classname.endswith("PageChangerImp")
               for item in generate.items_of(listing.external[7]))
    assert len(generate.pages(configuration.menu("Device_Living Room TV_default"))) == 2
    metrics = generate.T.Metrics.load(SCAFFOLD / "metrics.json")
    for name in configuration.menus():
        for value in M.walk(configuration.menu(name)):
            if not value.classname.endswith("FontRenderImp"):
                continue
            render = value.values()
            if render.get("m_font") is None or render.get("m_TextOffsets") is None:
                continue
            font = render["m_font"].items[0].values()
            width = render["m_TextOffsets"].values()["width"]
            for line in render["m_Text"].items:
                if line:
                    assert metrics.width(str(line), font["size"], bool(font["style"] & 1)) \
                        <= width, (name, str(line))


def test_names_the_remote_could_not_tell_apart_are_refused():
    twins = project()
    twins["activities"][1]["label"] = "watch tv"
    with pytest.raises(ValueError, match="two activitys|two activities"):
        generate.build(twins, directory=SCAFFOLD)


def test_the_backend_writes_the_configuration_the_remote_keeps(tmp_path):
    logged = []
    context = BuildContext(root=tmp_path, log=logged.append,
                           find_scaffold=lambda _id, _root: SCAFFOLD)
    result = backend.build_project({**project("pt"), "settings": {"locale": "pt"}},
                                   remotes.get("harmony-1000"), context)
    assert result.artifact == tmp_path / "Update.EzHex"
    contents = ezhex.read(result.artifact.read_bytes())
    assert contents.payload[:4] == b"PK\x03\x04" and contents.outside == 0
    assert ezhex.checksum(contents.payload) == contents.declared
    assert result.validation["problems"] == []
    assert backend.translations() == ["pt"]


# The envelope a Harmony 1000 took with `concordance -C` (WriteRegion(4)) and read back
# byte for byte: Logitech's short Update.EZHex header, CRLF, then the jar untouched.
PROVEN_HEADER = (
    b'<?xml version="1.0"?>\r\n<INFORMATION>\r\n'
    b'    <INTENDEDVERSION>\r\n        <PROTOCOL>11</PROTOCOL>\r\n        <SKIN>49</SKIN>\r\n'
    b'        <FLASH>0x01:0x49</FLASH>\r\n    </INTENDEDVERSION>\r\n'
    b'    <BINARYDATASIZE>%d</BINARYDATASIZE>\r\n'
    b'    <CHECKSUM>%d</CHECKSUM>\r\n</INFORMATION>\r\n')


def test_a_build_is_the_jar_in_the_header_a_1000_took(tmp_path):
    context = BuildContext(root=tmp_path, log=lambda _line: None,
                           find_scaffold=lambda _id, _root: SCAFFOLD)
    raw = backend.build_project(project(), remotes.get("harmony-1000"),
                                context).artifact.read_bytes()
    # the jar is what follows the header (a jar's entries carry the time it was built)
    jar = raw[raw.index(b"</INFORMATION>\r\n") + 16:]
    assert jar[:4] == b"PK\x03\x04" and config.read(jar).problems() == []
    x = 0x69
    for byte in jar:
        x ^= byte
    assert raw == PROVEN_HEADER % (len(jar), x) + jar


def test_the_header_says_the_remote_and_nothing_a_1000_could_differ_in():
    profile = remotes.get("harmony-1000")
    raw = ezhex.wrap(b"PK\x03\x04jar", profile, skin=53)
    header = ezhex.read(raw).header
    assert remotes.identify(header).id == "harmony-1000"
    assert remotes.identity_of(header) == {"arch": 11, "skin": 53, "flash": "0x01:0x49"}
    assert ezhex.stated(header) == ("arch", "skin", "flash")
    assert profile.identity_mismatches(remotes.identity_of(header), require_all=True,
                                       stated=ezhex.stated(header)) == []


def test_a_build_leaves_out_what_the_1000_cannot_send_by_name(tmp_path):
    """The build service is the GUI's way in: it takes out a command the 1000's IR store
    cannot hold (migrate.without_unsendable through backend.capability) and says so."""
    from afterglow import ir_signal
    from afterglow.build_service import ConfigBuildService
    chosen = project()
    chosen["settings"] = {"remote": "harmony-1000"}
    tv = chosen["devices"][0]
    tv["signals"]["Teletext"] = ir_signal.backend_opaque(
        {"harmony-pk": {"format": "command-code", "code": "0x01"}}, name="Teletext",
        provenance={"kind": "imported-config"})
    logged = []
    result = ConfigBuildService(tmp_path, logged.append).build_result(chosen)
    assert result.artifact.is_file()
    assert any("Teletext" in line and "left out" in line
               for line in logged)
    assert "Teletext" in tv["signals"]                  # the caller's project is untouched


def test_the_scaffold_carries_no_owner_and_no_words():
    from afterglow.backends.harmony_1000 import catalogue
    context = jser.read_object((SCAFFOLD / "templates" / "userconfiguration.bin").read_bytes())
    states = {M.state_name(s) for s in context.values()["m_states"].items}
    assert not any(name.endswith(("_Power", "_Input")) for name in states)
    assert (SCAFFOLD / "NOTICE.md").is_file()
    for path in sorted((SCAFFOLD / "templates" / "menu").glob("*.bin")):
        for value in M.walk(jser.read_object(path.read_bytes())):
            if value.classname.endswith("FontRenderImp"):
                said = value.values().get("m_wholeText")
                assert said is None or str(said) in ("", "60s", "10s") or \
                    catalogue.ENGLISH.marked(str(said)) is not None, (path.name, str(said))


def _text(value):
    for found in M.walk(value):
        if found.classname.endswith("FontRenderImp") and found.data[0].values.get("m_wholeText"):
            return str(found.data[0].values["m_wholeText"])
    return None


def _prompt(configuration, name):
    """A Help screen's question - its last label with a text box, after any title."""
    labels = []
    for page in generate.pages(configuration.menu(name)):
        for item in generate.items_of(page.external[5]):
            if not item.classname.endswith("LabelImp"):
                continue
            render = item.data[0].values.get("m_FontRender")
            box = render.data[0].values.get("m_TextOffsets") if render is not None else None
            said = render.data[0].values.get("m_wholeText") if render is not None else None
            if box is not None and box.values().get("width") and said:
                labels.append(str(said))
    return labels[-1] if labels else None


def menu_buttons(configuration, name):
    """[(a body button's text, the screens its action changes to)] for one screen."""
    out = []
    for page in generate.pages(configuration.menu(name)):
        for item in generate.items_of(page.external[5]):
            if item.classname.endswith("ButtonImp"):
                targets = [M.action(a).operands[0] for a in M.walk(item)
                           if M.is_a(a, "action.Action")
                           and M.action(a).name == "Menu.changeMenu"
                           and M.action(a).operands and isinstance(M.action(a).operands[0], str)]
                out.append((_text(item), targets))
    return out


def test_each_activity_gets_a_help_flow_and_the_assistant(built):
    configuration, _ = built
    names = set(configuration.menus())
    # Watch TV switches on the TV and the receiver, then sets two inputs: four steps
    base = "Watch TV_Synchronize"
    assert f"{base}_Step0_Confirmation" in names
    for step in range(1, 5):
        assert any(n.startswith(f"{base}_Step{step}_") and n.endswith(".Main") for n in names)
    for screen in ("Basic1", "Basic2", "Normal", "Normal_Suppress", "Normal_Suppress_Info"):
        assert f"Watch TV_HarmonyAssistant_{screen}" in names


def test_a_help_step_walks_forward_and_resends_going_back(built):
    configuration, _ = built
    step1 = "Watch TV_Synchronize_Step1_Living Room TV_PowerOn"
    main = dict((text, targets) for text, targets in menu_buttons(configuration, step1 + ".Main"))
    assert main["Yes"] == ["Watch TV_Synchronize_Step2_Receiver_PowerOn.Main"]
    assert main["No"] == [step1 + ".NowWorking"]            # the loop, re-sending the code
    # the No button re-sends the device's power code before it changes screen
    no = next(item for page in generate.pages(configuration.menu(step1 + ".Main"))
              for item in generate.items_of(page.external[5])
              if item.classname.endswith("ButtonImp") and _text(item) == "No")
    assert once(configuration, no.data[0].values["m_action"]) == [(0, TV.index("PowerOn"))]
    # the confirmation ends the step
    done = dict(menu_buttons(configuration, step1 + ".Confirmation"))
    assert done["Yes"] == ["Watch TV_Default"]


def test_the_help_words_are_the_projects_language():
    english, _ = generate.build(project("en"), directory=SCAFFOLD)
    portuguese, _ = generate.build(project("pt"), directory=SCAFFOLD)
    step = "Watch TV_Synchronize_Step1_Living Room TV_PowerOn.Main"
    assert _prompt(config.read(english), step) == "Is the Living Room TV on?"
    assert _prompt(config.read(portuguese), step) == "Living Room TV encontra-se ligado?"


def test_the_activity_starts_by_choosing_an_assistant_screen(built):
    configuration, _ = built
    enter = M.describe(_activity_object(configuration, "Watch TV").external[0])
    assert "HarmonyAssistantVisibility" in enter
    # it waits for what the start sends: the notice first, then the Assistant's choice
    assert enter.startswith("{Menu.changeMenu('Watch TV_ActivityStarting')")
    start = _activity_object(configuration, "Watch TV").external[0]
    [flush] = [M.action(a) for a in M.action_list(start) if M.is_a(a, "action.Action")
               and M.action(a).name == "Infrared.flush"]
    assert {"Watch TV_HarmonyAssistant_Normal", "Watch TV_Default"} <= \
        set(M.strings(flush.operands[2]))


def test_the_activity_screen_opens_help(built):
    configuration, _ = built
    activity = _activity_object(configuration, "Watch TV")
    bound = {M.event(M.binding(b)[0])[0]: M.binding(b)[1]
             for b in M.binding_list(activity.external[3])}
    assert "Virtual_ButtonClick_Help" in bound
    assert M.action(bound["Virtual_ButtonClick_Help"]).operands[0] == \
        "Watch TV_Synchronize_Step0_Confirmation"
    # the Help button on the activity screen raises that event
    for screen in configuration.menu("Watch TV_Default").external[8].custom()[2::2]:
        for page in generate.items_of(screen.external[3]):
            raised = [M.event(item.values()["m_action"])[0]
                      for item in generate.items_of(page.external[5])
                      if item.classname.endswith("ButtonImp")
                      and item.values()["m_action"] is not None
                      and item.values()["m_action"].classname.endswith("Event")]
            assert "Virtual_ButtonClick_Help" in raised


def test_a_toggle_only_device_is_re_sent_its_toggle_as_logitech_s_help_does():
    toggle = {"id": "box", "label": "Cable Box", "type": "SatelliteBox",
              "commands": [["Power", "Power", "", "", None]],
              "signals": {"Power": signal(9, 1)}, "power_cmd": "Power"}
    small = {"devices": [toggle],
             "activities": [{"id": "a", "label": "Cable", "control": "box",
                             "power_on_devices": ["box"]}],
             "settings": {"locale": "en"}}
    configuration = config.read(generate.build(small, directory=SCAFFOLD)[0])
    base = "Cable_Synchronize_Step1_Cable Box_PowerOn"
    # each No presses the toggle again and asks the other way round, until a Yes
    assert _prompt(configuration, base + ".Main") == "Is the Cable Box on?"
    assert _prompt(configuration, base + ".NowWorking") == "Now is the Cable Box on?"
    for screen, then in ((".Main", ".NowWorking"), (".NowWorking", ".Working"),
                         (".Working", ".NowWorking")):
        no = next(item for page in generate.pages(configuration.menu(base + screen))
                  for item in generate.items_of(page.external[5])
                  if item.classname.endswith("ButtonImp") and _text(item) == "No")
        assert once(configuration, no.data[0].values["m_action"]) == [(0, 0)]
        assert dict(menu_buttons(configuration, base + screen))["No"] == [base + then]


def test_an_input_of_several_presses_is_re_sent_whole_with_its_pauses():
    project_ = project("en")
    project_["devices"][0]["inputs"] = [["HDMI 1", ["InputHdmi1", {"delay_ms": 2500},
                                                    "Menu", "Select"]],
                                        ["HDMI 2", "InputHdmi2"]]
    configuration = config.read(generate.build(project_, directory=SCAFFOLD)[0])
    [main] = [name for name in configuration.menus()
              if name.endswith("_Living Room TV_SetInput HDMI 1.Main")]
    no = next(item for page in generate.pages(configuration.menu(main))
              for item in generate.items_of(page.external[5])
              if item.classname.endswith("ButtonImp") and _text(item) == "No")
    waits = [M.integer_value(M.action(a).operands[1]) for a in M.walk(no)
             if M.is_a(a, "action.Action") and M.action(a).name == "Infrared.delay"]
    assert sends(no.data[0].values["m_action"]) and 25 in waits
    assert _prompt(configuration, main) == "Is the Living Room TV set to the HDMI 1 input?"


def test_off_has_its_own_help_and_assistant(built):
    configuration, _ = built
    names = set(configuration.menus())
    assert "PowerOff_Synchronize_Step0_Confirmation" in names
    assert "PowerOff_HarmonyAssistant_Basic1" in names
    off = next(v for v in M.walk(configuration.user_configuration()) if M.is_a(v, "base.Activity"))
    assert "HarmonyAssistantVisibility" in M.describe(off.external[0])
    assert any(M.event(M.binding(b)[0])[0] == "Virtual_ButtonClick_Help"
               for b in M.binding_list(off.external[3]))



def test_off_switches_every_device_off_and_then_shows_the_assistant(built):
    """Off's last step is the lookup that switches every device off; the Assistant goes
    where its screen was shown, as in Logitech's own configurations. Putting it in place
    of the last step left a build's Off switching nothing off."""
    configuration, _ = built
    off = next(v for v in M.walk(configuration.user_configuration())
               if M.is_a(v, "base.Activity"))
    steps = [M.action(a) for a in M.action_list(off.external[0])]
    assert [s.name for s in steps] == ["Menu.changeMenu", "Lookup.fromState",
                                       "State.evaluate", "State.setValue",
                                       "Lookup.fromState"]
    (_key, switch_off), = M.lookup_table(steps[-1].operands[0])
    assert [(M.state_name(M.action(a).operands[0]), M.integer_value(M.action(a).operands[1]))
            for a in M.action_list(switch_off)] == [("Living_Room_TV_Power", 0),
                                                    ("Receiver_Power", 0)]

def test_off_goes_in_the_order_chosen():
    """`power_off_order` orders the 1000's Off as every other remote's: a soundbar the TV
    switches off over HDMI-CEC needs its own Off first."""
    chosen = project()
    chosen["power_off_order"] = ["amp", "tv"]
    data, _ = generate.build(chosen, directory=SCAFFOLD)
    off = next(v for v in M.walk(config.read(data).user_configuration())
               if M.is_a(v, "base.Activity"))
    steps = [M.action(a) for a in M.action_list(off.external[0])]
    (_key, switch_off), = M.lookup_table(steps[-1].operands[0])
    assert [M.state_name(M.action(a).operands[0]) for a in M.action_list(switch_off)] == [
        "Receiver_Power", "Living_Room_TV_Power"]


def _activity_object(configuration, label):
    for value in M.walk(configuration.menu(generate.LIST_SCREEN)):
        if M.is_a(value, "base.Activity"):
            if any(M.action(a).operands and M.action(a).operands[0] == f"{label}_Default"
                   for a in M.walk(value) if M.is_a(a, "action.Action")
                   and M.action(a).name == "Menu.changeMenu"):
                return value
    raise LookupError(label)


def test_a_write_says_which_files_of_the_jar_it_changes():
    """Test write shows this before it writes (first_write.py)."""
    one, two = built_payload(), project()
    two["activities"][0]["label"] = "Watch Films"
    two = generate.build(two, directory=SCAFFOLD)[0]
    report = backend.compare_payloads(one, two)
    assert report["kind"] == "harmony-1000-jar-entry-sha256"
    assert (report["size before"], report["size after"]) == (len(one), len(two))
    assert "data/menu/Watch TV_Default.bin" in report["removed"]
    assert "data/menu/Watch Films_Default.bin" in report["added"]
    assert config.USER_CONFIGURATION in report["changed"]
    assert "data/SsIr.bin" not in report["changed"]
    assert report["unchanged"] > 256                     # the toolkit and the theme
    same = backend.compare_payloads(one, one)
    assert not (same["added"] or same["removed"] or same["changed"])


def built_payload() -> bytes:
    return generate.build(project(), directory=SCAFFOLD)[0]


@pytest.mark.parametrize("kind, picture", [
    ("DvdCd", "devices/DvdCd"), ("DvdRecorder", "devices/DvdCd"), ("Pvr", "devices/Pvr"),
    ("CableBox", "devices/Satellite"), ("Amplifier", "devices/Receiver")])
def test_a_device_is_drawn_with_the_theme_s_picture_of_it(kind, picture):
    """A DVD player and a PVR were drawn as a satellite dish."""
    assert generate.device_icon(kind).endswith(f"{picture}.png")
    assert (SCAFFOLD / "jar" / "image" / generate.device_icon(kind)).is_file()
    assert kind in remotes.get("harmony-1000").device_types


def test_every_activity_type_has_a_picture_in_the_theme():
    for _label, kind in remotes.get("harmony-1000").vocabulary["activity_types"]:
        assert (SCAFFOLD / "jar" / "image" / generate.activity_icon(kind)).is_file(), kind
    assert generate.activity_icon("VirtualPvr").endswith("/VirtualPvr.png")


def test_the_profile_offers_only_the_keys_a_build_binds():
    """It listed transport and number keys, which a 1000 does not have: a command put on
    one was built onto no key, and nothing said so."""
    from afterglow.backends.harmony_1000.devices import KEY_EVENTS
    profile = remotes.get("harmony-1000")
    assert set(profile.hard_keys) == set(KEY_EVENTS)
    assert set(profile.vocabulary["hard_key_labels"]) == set(profile.hard_keys)


def test_both_boards_seen_on_a_1000_are_known():
    """1.10.2 on the remote first identified, 1.10.0 on the one written to."""
    profile = remotes.get("harmony-1000")
    for board in ("1.10.2", "1.10.0"):
        live = {"arch": 11, "skin": 49, "flash": "0x01:0x49", "board": board,
                "software_type": 0}
        assert profile.identity_mismatches(live, require_all=True) == []


def test_every_timing_the_device_editor_offers_changes_what_is_built():
    # "Pause before a command" and the 1100's Advanced properties were offered too, and no
    # build of the 1000 ever read them
    profile = remotes.get("harmony-1000")
    before = generate.build(project(), directory=SCAFFOLD)[0]
    for field in profile.timing_fields:
        chosen = project()
        chosen["devices"][0][field] = True if field == "always_on" else 700
        assert generate.build(chosen, directory=SCAFFOLD)[0] != before, field
    assert "advanced" not in profile.device_pages + profile.activity_pages


def _sends_and_waits(value) -> list:
    from afterglow.backends.harmony_1000 import importing
    return [(act.name.split(".")[1], *(M.integer_value(o) for o in act.operands[:2]))
            for act in importing._in_order(value, ("Infrared.send", "Infrared.delay"))]


def test_the_devices_are_numbered_in_off_s_order_as_the_firmware_sends_by_number():
    # in the emulator, codes asked for together went out by the devices' numbers in
    # SsIr.bin, the first device's first, so a list in another order changed nothing
    chosen = project()
    plain = config.read(generate.build(chosen, directory=SCAFFOLD)[0])
    chosen["power_off_order"] = ["amp", "tv"]
    made = config.read(generate.build(chosen, directory=SCAFFOLD)[0])

    def frames(configuration):
        return [ssir_sequence.first_frame(device[0]) for device in
                ssir_sequence.parse(configuration.get("data/SsIr.bin"))]
    assert frames(made) == frames(plain)[::-1]
    # what the screens and keys send goes with them, and reads back as the same project
    stored = ssir_sequence.parse(made.get("data/SsIr.bin"))
    sent = {tuple(step[1:]) for menu in made.menus()
            for step in _sends_and_waits(made.menu(menu)) if step[0] == "send"}
    assert sent and all(number < len(stored[device]) for device, number in sent)
    from afterglow.backends.harmony_1000 import importing
    read = importing.Reader(config.write(made)).project()
    assert [d["label"] for d in read["devices"]] == [d["label"] for d in chosen["devices"]]
    assert read["power_off_order"] == ["receiver", "living-room-tv"]


def test_a_pause_in_a_button_s_sequence_holds_the_devices_that_follow_it():
    # a wait holds only its own device's queue: a command to another device went out at once
    chosen = project()
    macro = [["command", "tv", "Red"], ["delay", "tv", 2000], ["command", "amp", "InputCd"]]
    chosen["activities"][0]["soft_buttons"] = [{"label": "Both", "macro": macro}]
    chosen["activities"][0]["enter"] = [["delay", "tv", 1500], ["input", "amp", "DVD"]]
    from afterglow.backends.harmony_1000 import importing
    data = generate.build(chosen, directory=SCAFFOLD)[0]
    reader = importing.Reader(data)
    [both] = [_sends_and_waits(item.data[0].values.get("m_action"))
              for item in M.walk(reader.menus["Watch TV_Default"])
              if item.classname.endswith("ButtonImp") and importing._text(item) == "Both"]
    assert [step for step in both if step[0] == "delay" and step[2] > 1] == [
        ("delay", 0, 20), ("delay", 1, 20)]
    read = reader.project()["activities"][0]
    [button] = [b for _group, buttons in read["screen_groups"] for b in buttons
                if isinstance(b, dict) and b.get("label") == "Both"]
    assert [step for step in button["macro"] if step[0] == "delay"] == [
        ["delay", "living-room-tv", 2000]]
    # an activity's start keeps the one wait it has
    assert [step for step in read["enter"] if step[0] == "delay"] == [
        ["delay", "living-room-tv", 1500]]
