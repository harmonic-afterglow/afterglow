"""Importing a Harmony 1000 configuration back into a project (importing.py).

The surest check is a round trip: a project built to a configuration and read back should
describe the same devices and activities, and build again. The configuration keeps no
command names, so a command is recovered by the key that sends it, the input it sets or
the words on its button; the rest are numbered, which these tests pin."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCAFFOLD = ROOT / "src" / "afterglow" / "scaffolds" / "harmony-1000"

from afterglow import project_devices, remotes
from afterglow.backends.harmony_1000 import backend, config, generate, importing

_spec = importlib.util.spec_from_file_location("tg", ROOT / "tests" /
                                               "test_harmony_1000_generate.py")
tg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tg)


def _import(project):
    data, _ = generate.build(project, directory=SCAFFOLD)
    return importing.Reader(data).project()


def test_a_built_configuration_reads_back_as_its_devices():
    project = _import(tg.project("en"))
    devices = {d["label"]: d for d in project["devices"]}
    assert set(devices) == {"Living Room TV", "Receiver"}
    for device in devices.values():
        project_devices.validate(device)
    tv = devices["Living Room TV"]
    assert tv["type"] == "Television"
    assert tv["power_on_cmd"] == "PowerOn" and tv["power_off_cmd"] == "PowerOff"
    # the inputs the activities set are named from the Help steps
    assert ["HDMI 1", "HDMI 1"] in [[i[0], i[0]] for i in tv["inputs"]]


def test_a_command_is_named_by_the_key_that_sends_it():
    project = _import(tg.project("en"))
    tv = next(d for d in project["devices"] if d["label"] == "Living Room TV")
    # the project binds Select, VolumeUp (etc.) on the TV; the import recovers those names
    names = {row[0] for row in tv["commands"]}
    assert {"Select", "VolumeUp", "ChannelUp"} <= names
    # a command bound to a key carries that key as its slot
    select = next(row for row in tv["commands"] if row[0] == "Select")
    assert select[4] == "Select"


def test_an_imported_configuration_builds_again():
    project = _import(tg.project("pt"))
    data, skipped = generate.build(project, directory=SCAFFOLD)
    assert skipped == []
    assert config.read(data).problems() == []


def test_the_backend_imports_through_the_profile():
    data, _ = generate.build(tg.project("en"), directory=SCAFFOLD)
    result = backend.import_project(data, remotes.get("harmony-1000"), {})
    assert result.project["settings"]["remote"] == "harmony-1000"
    assert len(result.project["devices"]) == 2
    assert len(result.project["activities"]) == 2


def test_import_reads_a_configuration_from_a_directory(tmp_path):
    data, _ = generate.build(tg.project("en"), directory=SCAFFOLD)
    (tmp_path / "Config.EzHex").write_bytes(data)
    result = backend.import_project(str(tmp_path), remotes.get("harmony-1000"), {})
    assert len(result.project["devices"]) == 2


def test_import_reads_the_jar_wrapped_or_bare(tmp_path):
    import re

    from afterglow import ezhex
    data, _ = generate.build(tg.project("en"), directory=SCAFFOLD)
    profile = remotes.get("harmony-1000")
    wrapped = ezhex.wrap(data, profile)
    for name, raw in (("bare.EzHex", data), ("Update.EzHex", wrapped)):
        (tmp_path / name).write_bytes(raw)
        result = backend.import_project(str(tmp_path / name), profile, {})
        assert len(result.project["devices"]) == 2, name
        assert not any("checksum" in note for note in result.warnings)
    wrong = ezhex.checksum(data) ^ 1
    damaged = re.sub(rb"<CHECKSUM>\d+<", b"<CHECKSUM>%d<" % wrong, wrapped)
    result = backend.import_project(damaged, profile, {})
    assert any("checksum" in note for note in result.warnings)
    with pytest.raises(ValueError, match="short"):
        backend.import_project(wrapped[:-10], profile, {})


def test_an_activity_s_own_keys_come_back_as_it_bound_them():
    """Logitech bound each activity's keys one by one. A key its roles would not route
    the same way - a television's page keys on its Watch TV, which the television's own
    page leaves free - came back without its command, and the build left it doing
    nothing; a key the activity left free came back bound."""
    project = tg.project("en")
    watch = project["activities"][0]
    watch["hard_macros"] = {"UpArrow": [["command", "tv", "Teletext"]],
                            "ChannelUp": [["command", "amp", "InputCd"]]}
    watch["bound_keys"] = ["ChannelUp", "UpArrow", "VolumeUp"]
    back = _import(project)["activities"][0]
    assert back["bound_keys"] == ["ChannelUp", "UpArrow", "VolumeUp"]
    assert back["hard_macros"] == {"UpArrow": [["command", "living-room-tv", "Teletext"]],
                                   "ChannelUp": [["command", "receiver", "InputCd"]]}


LOGITECH = sorted((ROOT / "configs" / "1000").glob("*/Config.EzHex"))


@pytest.mark.skipif(not LOGITECH, reason="no Logitech Harmony 1000 configuration here")
@pytest.mark.parametrize("path", LOGITECH, ids=lambda p: p.parent.name)
def test_every_activity_key_of_a_logitech_configuration_survives_a_rebuild(path):
    """Imported and built again, each activity binds the keys Logitech's did, sending the
    same infrared: the silence before it, the press and what it repeats while the key is
    held (sequences are renumbered, so they are compared by what they play)."""
    def keys(data):
        reader = importing.Reader(data)
        out = {}
        for tile in tg.activities(reader.config):
            out[len(out)] = {slot: [importing._played(reader.sequences[d][s])
                                    for d, s in plays]
                             for slot, plays in reader._key_bindings(tile).items()}
        return out
    original = path.read_bytes()
    rebuilt, _ = generate.build(importing.Reader(original).project(), directory=SCAFFOLD)
    assert keys(rebuilt) == keys(original)


def test_the_import_menu_takes_the_jar_as_the_remote_keeps_it(tmp_path):
    """File > Import refused a 1000's own Config.EzHex - the bare jar, as an FTP copy off
    the remote is - with "no <INFORMATION> header": the 1000's backend now wraps it for
    the remote its manifest names. A zip that is no configuration is still refused."""
    import io
    import zipfile

    from afterglow import ezhex
    from afterglow.importer import import_file
    from afterglow.problems import Problem
    data, _ = generate.build(tg.project("en"), directory=SCAFFOLD)
    for name, raw in (("Config.EzHex", data),
                      ("Update.EzHex", ezhex.wrap(data, remotes.get("harmony-1000")))):
        (tmp_path / name).write_bytes(raw)
        result = import_file(tmp_path / name)
        assert result.project["settings"]["remote"] == "harmony-1000", name
        assert len(result.project["devices"]) == 2 and len(result.project["activities"]) == 2
    other = io.BytesIO()
    with zipfile.ZipFile(other, "w") as archive:
        archive.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\r\n")
    (tmp_path / "Region_4.EzHex").write_bytes(other.getvalue())
    with pytest.raises(Problem, match="'Region_4.EzHex' is not a Harmony configuration file"):
        import_file(tmp_path / "Region_4.EzHex")


def test_an_input_of_several_presses_comes_back_whole():
    # a source key and then a menu's keys, as a television reaching HDMI 1 through its menu
    project = tg.project("en")
    tv = project["devices"][0]
    tv["inputs"] = [["HDMI 1", ["InputHdmi1", "Menu", "Select"]], ["HDMI 2", "InputHdmi2"]]
    imported = _import(project)
    tv = next(d for d in imported["devices"] if d["label"] == "Living Room TV")
    # the input named from the Help step that re-sends it; every press, in the order the
    # remote makes them, by its command's own name
    assert tv["inputs"][0] == ["HDMI 1", ["InputHdmi1", "Menu", "Select"]]
    # the other input is still a single press
    assert isinstance(tv["inputs"][1][1], str)
    # and it builds to the same start
    original, _ = generate.build(project, directory=SCAFFOLD)
    again, skipped = generate.build(imported, directory=SCAFFOLD)
    assert skipped == []
    presses = [(value, len(sent)) for value, sent in
               _state_sends(config.read(original), "Living_Room_TV_Input")]
    assert presses and presses == [(value, len(sent)) for value, sent in
                                   _state_sends(config.read(again), "Living_Room_TV_Input")]
    assert (0, 3) in presses


def _state_sends(configuration, name):
    """[(value, the sequences its transition sends)] of one state variable."""
    from afterglow.backends.harmony_1000 import model as M
    for value in M.walk(configuration.user_configuration()):
        if M.is_a(value, "state.StateVariable") and M.state_name(value) == name:
            return sorted((dst, tuple(tg.sends(action)))
                          for (_src, dst), action in importing._transitions(value).items())
    return []


def test_a_key_s_presses_come_back_in_order_and_repeated():
    project = tg.project("en")
    project["activities"][0]["hard_macros"] = {
        "PrevChannel": [["command", "tv", "Menu"], ["delay", "tv", 500], ["command", "tv", "Select"],
                 ["command", "tv", "Select"], ["command", "tv", "Red"]]}
    imported = _import(project)
    watch = next(a for a in imported["activities"] if a["label"] == "Watch TV")
    assert [step[2] for step in watch["hard_macros"]["PrevChannel"]] == \
        ["Menu", 500, "Select", "Select", "Red"]


def _start_values(configuration, label):
    """{state: value} an activity's start sets, by its label."""
    from afterglow.backends.harmony_1000 import model as M
    for act in tg.activities(configuration):
        if f"{label}_Default" not in M.strings(act.external[0]):
            continue
        out = {}
        for found in M.walk(act.external[0]):
            if M.is_a(found, "action.Action"):
                step = M.action(found)
                name = M.state_name(step.operands[0]) if step.operands else None
                if step.name == "State.setValue" and name:
                    out[name] = M.integer_value(step.operands[1])
        return out
    raise AssertionError(f"no activity {label!r}")


def test_a_device_the_start_switches_on_stays_on_though_it_plays_no_role():
    # sound and pictures through the receiver; the television is only switched on and set
    # to its input - the import once kept the roles alone, and the rebuild turned it off
    project = tg.project("en")
    watch = project["activities"][0]
    watch.update({"display": "amp", "control": "amp", "volume": "amp",
                  "power_on_devices": ["tv", "amp"]})
    original = config.read(generate.build(project, directory=SCAFFOLD)[0])
    assert _start_values(original, "Watch TV")["Living_Room_TV_Power"] == 1
    imported = _import(project)
    again = config.read(generate.build(imported, directory=SCAFFOLD)[0])
    assert _start_values(again, "Watch TV")["Living_Room_TV_Power"] == 1
    assert _start_values(again, "Watch TV")["Receiver_Power"] == 1
    assert next(a for a in imported["activities"]
                if a["label"] == "Watch TV")["power_on_devices"] == ["living-room-tv", "receiver"]


def test_a_start_switches_on_sets_inputs_then_switches_the_rest_off_and_comes_back_so():
    from afterglow.backends.harmony_1000 import model as M

    def order(configuration):
        # what the start of Watch TV sets, in order, the values left out
        start = next(act.external[0] for act in tg.activities(configuration)
                     if "Watch TV_Default" in M.strings(act.external[0]))
        names = [(M.state_name(s.operands[0]), M.integer_value(s.operands[1]))
                 for s in importing._in_order(start, ("State.setValue",))]
        return [name if "_Input" in name else f"{name}={value}" for name, value in names
                if name and name.endswith(("_Power", "_Input"))]
    project = tg.project("en")
    project["devices"].append(tg.device("box", "Box", "Pvr", 9, ["PowerOn", "PowerOff"], {}, []))
    project["activities"][0]["power_on_devices"] = ["amp", "tv"]
    original = config.read(generate.build(project, directory=SCAFFOLD)[0])
    made = order(original)
    assert made[:2] == ["Receiver_Power=1", "Living_Room_TV_Power=1"]
    assert "Living_Room_TV_Input" in made and made[-1] == "Box_Power=0"
    imported = _import(project)
    assert imported["activities"][0]["power_on_devices"] == ["receiver", "living-room-tv"]
    assert order(config.read(generate.build(imported, directory=SCAFFOLD)[0])) == made


def test_a_start_that_waits_for_one_device_before_the_next_is_read_whole_and_said():
    # one of Logitech's switches the devices it does not use off only once the rest has
    # been sent (Infrared.flush); a build does not
    from afterglow.backends.harmony_1000 import model as M
    made = config.read(generate.build(tg.project("en"), directory=SCAFFOLD)[0])
    plain = importing.Reader(config.write(made))
    before = plain.project()
    assert not [note for note in plain.notes if "goes on to the others" in note]
    menu = made.menu(generate.LIST_SCREEN)
    kit = M.Kit.collect(made.user_configuration(), menu)
    for activity in [v for v in M.walk(menu) if M.is_a(v, "base.Activity")]:
        first, *rest = M.action_list(activity.external[0])
        activity.external[0] = kit.action_list(
            [first, kit.action("Infrared.flush", 1, 0, kit.action_list(rest))])
    made.put_menu(generate.LIST_SCREEN, menu)
    reader = importing.Reader(config.write(made))
    assert reader.project() == before
    assert [note for note in reader.notes if "goes on to the others" in note]


def test_off_comes_back_in_the_order_it_switched_devices_off():
    project = tg.project("en")
    project["power_off_order"] = ["amp", "tv"]
    imported = _import(project)
    assert imported["power_off_order"] == ["receiver", "living-room-tv"]
    again = config.read(generate.build(imported, directory=SCAFFOLD)[0])
    steps = sorted((int(name.split("_Synchronize_Step")[1].split("_")[0]), name)
                   for name in again.menus()
                   if name.startswith("PowerOff_Synchronize_Step") and name.endswith(".Main"))
    assert [name for _n, name in steps] == [
        "PowerOff_Synchronize_Step1_Receiver_PowerOff.Main",
        "PowerOff_Synchronize_Step2_Living Room TV_PowerOff.Main"]


def test_devices_come_back_in_the_order_of_the_remote_s_device_list(monkeypatch):
    # Logitech's list is the account's order, which need not be the IR store's
    monkeypatch.setattr(importing.Reader, "_listed_devices",
                        lambda self: ["Receiver", "Living Room TV"])
    imported = _import(tg.project("en"))
    assert [d["label"] for d in imported["devices"]] == ["Receiver", "Living Room TV"]


def test_a_device_s_waits_come_back_as_its_timing():
    project = tg.project("en")
    project["devices"][0].update({"power_delay": 4000, "input_delay": 700})
    imported = _import(project)
    tv = next(d for d in imported["devices"] if d["label"] == "Living Room TV")
    assert (tv["power_delay"], tv["input_delay"]) == (4000, 700)
    amp = next(d for d in imported["devices"] if d["label"] == "Receiver")
    # the other keeps its own wait, and no settle time where it had none
    assert amp["power_delay"] == 3000 and "input_delay" not in amp


def test_an_activity_s_own_presses_come_back_in_its_start_and_leave():
    project = tg.project("en")
    watch = project["activities"][0]
    watch["enter"] = [["input", "amp", "DVD"], ["command", "tv", "Menu"],
                      ["delay", "tv", 500], ["command", "tv", "Red"]]
    watch["leave"] = [["command", "tv", "Red"]]
    imported = _import(project)
    again = next(a for a in imported["activities"] if a["label"] == "Watch TV")
    # `input`, the older spelling of one more input at the end, is a step like the rest
    assert again["enter"] == [["input", "receiver", "DVD"],
                              ["command", "living-room-tv", "Menu"],
                              ["delay", "living-room-tv", 500],
                              ["command", "living-room-tv", "Red"],
                              ["input", "living-room-tv", "HDMI 1"]]
    assert again["leave"] == [["command", "living-room-tv", "Red"]]
    # and a project without them builds as it did: nothing added to its start
    plain = next(a for a in _import(tg.project("en"))["activities"]
                 if a["label"] == "Watch TV")
    assert "leave" not in plain
    assert plain["enter"] == [["input", "receiver", "DVD"],
                              ["input", "living-room-tv", "HDMI 1"]]


def test_a_pause_between_two_inputs_stays_between_them():
    """A build set an activity's inputs before its other steps, so a pause between two of
    them would have come after both, and an import left it out."""
    project = tg.project("en")
    watch = project["activities"][0]
    del watch["input"]
    watch["enter"] = [["input", "amp", "DVD"], ["delay", "amp", 2000],
                      ["input", "tv", "HDMI 1"]]
    data, skipped = generate.build(project, directory=SCAFFOLD)
    reader = importing.Reader(data)
    back = reader.project()["activities"][0]
    assert skipped == [] and reader.notes == []
    assert back["enter"] == [["input", "receiver", "DVD"], ["delay", "receiver", 2000],
                             ["input", "living-room-tv", "HDMI 1"]]


def test_an_input_set_on_leaving_comes_back():
    project = tg.project("en")
    project["activities"][0]["leave"] = [["command", "tv", "Red"], ["input", "tv", "HDMI 1"]]
    back = _import(project)["activities"][0]
    assert back["leave"] == [["command", "living-room-tv", "Red"],
                             ["input", "living-room-tv", "HDMI 1"]]


def _page_of_buttons(activity) -> list:
    """The buttons of an activity's page of buttons, the places at its edge left out."""
    return [entry for entry in dict(activity["screen_groups"])["Misc"]
            if "slot" not in entry]


def test_a_button_of_several_steps_comes_back_whole():
    """It came back as its first press alone."""
    project = tg.project("en")
    project["activities"][0]["soft_buttons"] = [
        ["Teletext", "tv", "Teletext"],
        {"label": "Movie Night", "macro": [["command", "tv", "Menu"], ["delay", "tv", 500],
                                           ["command", "tv", "Select"]]}]
    back = _import(project)["activities"][0]
    assert _page_of_buttons(back) == [
        {"label": "Teletext", "position": 0, "device": "living-room-tv",
         "command": "Teletext"},
        {"label": "Movie Night", "position": 1, "macro": [
            ["command", "living-room-tv", "Menu"], ["delay", "living-room-tv", 500],
            ["command", "living-room-tv", "Select"]]}]


def test_a_command_only_an_activity_s_button_sends_is_still_its_device_s():
    """A device page that leaves a command out: the button was dropped with it."""
    project = tg.project("en")
    project["devices"][0]["screen_buttons"] = [["Red", "Red"]]
    project["activities"][0]["soft_buttons"] = [["Text", "tv", "Teletext"]]
    imported = _import(project)
    assert _page_of_buttons(imported["activities"][0]) == [
        {"label": "Text", "position": 0, "device": "living-room-tv", "command": "Text"}]
    tv = next(d for d in imported["devices"] if d["label"] == "Living Room TV")
    assert "Text" in tv["signals"]
    assert [entry[0] for entry in tv["screen_buttons"]] == ["Red"]


def test_a_command_no_page_shows_is_named_by_its_key_and_its_input():
    """Logitech's device pages leave out what a key, the power or an input sends: those
    commands' own names are nowhere, and they are named by what sends them."""
    project = tg.project("en")
    project["devices"][0]["screen_buttons"] = [["Red", "Red"]]
    tv = next(d for d in _import(project)["devices"] if d["label"] == "Living Room TV")
    names = {row[0]: row[4] for row in tv["commands"]}
    assert names["VolumeMute"] == "VolumeMute" and "Mute" not in names
    assert {"PowerOn", "PowerOff", "HDMI 1", "Red"} <= set(names)
    # no activity sets HDMI 2 and no button shows it: neither name is in the file
    assert [entry[0] for entry in tv["inputs"]] == ["HDMI 1", "Input 2"]


def test_what_an_activity_switches_off_and_leaves_alone_comes_back():
    """A start that neither switches a device on nor off leaves it as it is. That came
    back unsaid, and the next build switched the device off."""
    project = tg.project("en")
    music = project["activities"][1]
    off = _import(project)["activities"][1]
    assert off["power_on_devices"] == ["receiver"]
    assert off["power_off_devices"] == ["living-room-tv"]
    assert "power_leave_devices" not in off
    music["power_leave_devices"] = ["tv"]
    data, _ = generate.build(project, directory=SCAFFOLD)
    left = importing.Reader(data).project()
    assert left["activities"][1]["power_leave_devices"] == ["living-room-tv"]
    assert "power_off_devices" not in left["activities"][1]
    again, _ = generate.build(left, directory=SCAFFOLD)
    label = music["label"]
    assert _start_values(config.read(again), label) == _start_values(config.read(data), label)


def test_a_key_bound_twice_keeps_the_binding_that_sends(monkeypatch):
    monkeypatch.setattr(importing.M, "is_a", lambda *_a: True)
    monkeypatch.setattr(importing.M, "binding_list", lambda bindings: bindings)
    monkeypatch.setattr(importing.M, "binding", lambda pair: pair)
    monkeypatch.setattr(importing.M, "event", lambda name: (name,))
    monkeypatch.setattr(importing.Reader, "_sends", lambda _self, action: action)
    mode = type("Mode", (), {"external": [None, None, None, [
        ("ButtonClick_Select", []), ("ButtonClick_Select", [(0, 1)]),
        ("ButtonClick_Select", [(0, 2)])]]})
    reader = object.__new__(importing.Reader)
    assert reader._key_actions(mode) == {"Select": [(0, 1)]}


def test_off_s_devices_come_back():
    project = tg.project("en")
    assert _import(project)["power_off_all"] == ["living-room-tv", "receiver"]
    project["power_off_all"] = ["amp"]
    assert _import(project)["power_off_all"] == ["receiver"]


def test_an_activity_s_roles_are_read_from_what_it_does():
    """The volume keys said nothing of who the other keys go to, and the display was the
    last device switched on."""
    project = tg.project("en")
    project["activities"][0]["power_on_devices"] = ["amp", "tv"]
    watch = _import(project)["activities"][0]
    assert (watch["display"], watch["volume"], watch["control"]) == \
        ("living-room-tv", "receiver", "living-room-tv")
    # one key of its own is more than the three volume keys
    project["activities"][0].update(control=None, hard_macros={
        "PrevChannel": [["command", "tv", "Red"]]})
    assert _import(project)["activities"][0]["control"] == "living-room-tv"


@pytest.mark.parametrize("icon, kind", [("DvdCd", "DvdCd"), ("Pvr", "Pvr"),
                                        ("Satellite", "Satellite")])
def test_a_device_s_icon_from_logitech_s_later_theme_names_its_type(monkeypatch, icon, kind):
    # a 2019 configuration draws a DVD player and a PVR with icons of their own
    project = tg.project("en")
    for device in project["devices"]:
        device["type"] = kind
    assert {d["type"] for d in _import(project)["devices"]} == {kind}
    monkeypatch.setattr(importing, "_image_stems", lambda item, images: [icon])
    imported = _import(tg.project("en"))
    assert {d["type"] for d in imported["devices"]} == {kind}
    assert kind in remotes.get("harmony-1000").vocabulary["device_types"]


@pytest.mark.parametrize("language", ["en", "pt"])
def test_an_imported_project_builds_in_the_language_its_screens_were_written_in(language):
    imported = _import(tg.project(language))
    assert imported["settings"]["locale"] == language
    again = config.read(generate.build(imported, directory=SCAFFOLD)[0])
    step = "Watch TV_Synchronize_Step1_Living Room TV_PowerOn.Main"
    assert tg._prompt(again, step) == {"en": "Is the Living Room TV on?",
                                       "pt": "Living Room TV encontra-se ligado?"}[language]
