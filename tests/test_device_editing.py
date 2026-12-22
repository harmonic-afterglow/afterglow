"""Two things the device pages got wrong, both found by using them.

**Address and Command did nothing.** For a command that carries a captured code -
which is every command on a device imported from a real configuration -
`builder.devices.code_for` returns the stored code and never looks at the address or
command bytes. The table offered two editable boxes anyway, pre-filled with 00, so the
only honest description of them was decorative.

**Changing the model produced a device that would not build.** The Search tab is on the
edit dialog too, so a model can be swapped. Doing it replaced the command list on screen
while `_collect` went on carrying the previous model's codes and protocol: 61 of 72
commands ended up with no code, and the build stopped.
"""
import pytest

@pytest.fixture(scope="module")
def templates(qapp_or_skip, synthetic_device_templates):
    return synthetic_device_templates


def model(templates, name):
    match = next((t for t in templates if t.get("model") == name), None)
    if match is None:
        pytest.skip(f"{name} is not in the library")
    return match


def made(templates, name):
    from afterglow.gui.device_wizard import DeviceWizard
    wizard = DeviceWizard(templates, project={"devices": [], "settings": {}})
    wizard._on_template_selected(model(templates, name))
    spec = wizard._collect()
    spec["id"] = "40009001"
    return spec


# captured codes
def test_a_captured_command_does_not_offer_bytes_that_are_ignored(templates):
    from afterglow.qt.QtCore import Qt
    from afterglow.gui.device_wizard import DeviceWizard
    wizard = DeviceWizard(templates, project={"devices": [], "settings": {}})
    wizard._on_template_selected(model(templates, "Captured Controller"))
    table = wizard.page_cmds.table
    for column in (2, 3):
        item = table.item(0, column)
        assert not (item.flags() & Qt.ItemFlag.ItemIsEditable), \
            "a byte the builder never reads is still offered for editing"
    assert table.item(0, 2).text() == "captured"
    # an RC6 Code of Afterglow's own RC6 program: converted, its transmission fixed
    assert table.item(0, 3).text().startswith("Read from the remote")


def test_a_generated_command_stays_editable(templates):
    """The columns are real for a device whose codes are built from a codec - this must
    not have been fixed by disabling them everywhere."""
    from afterglow.qt.QtCore import Qt
    from afterglow.gui.device_wizard import DeviceWizard
    wizard = DeviceWizard(templates, project={"devices": [], "settings": {}})
    wizard._on_template_selected(model(templates, "Generated Player"))
    item = wizard.page_cmds.table.item(0, 2)
    assert item.flags() & Qt.ItemFlag.ItemIsEditable
    assert item.text() and item.text() != "captured"


def test_semantic_signal_parameters_fill_the_hex_cells_and_edits_reach_the_signal(
        qapp_or_skip):
    from afterglow import ir_signal
    from afterglow.gui.device_commands import CommandsPage

    existing = {
        "commands": [["Youtube", "YouTube", "", "", None]],
        "signals": {
            "Youtube": ir_signal.protocol_signal(
                "samsung32", {"address": 0x07, "command": 0xFA}),
        },
    }
    page = CommandsPage(existing)

    assert page.table.item(0, 2).text() == "07"
    assert page.table.item(0, 3).text() == "FA"
    page.table.item(0, 3).setText("F4")
    signals = page.updated_signals()
    assert signals["Youtube"]["parameters"] == {"address": 0x07, "command": 0xF4}


def test_showing_the_code_does_not_lose_the_stored_bytes(templates):
    """The cell shows the code; the values behind it have to survive a round trip."""
    original = model(templates, "Captured Controller")["commands"]
    rebuilt = made(templates, "Captured Controller")["commands"]
    assert [tuple(c)[:4] for c in rebuilt] == [tuple(c)[:4] for c in original]


# swapping the model
def swapped(templates, was, now):
    from afterglow.gui.device_editor import DeviceEditor
    device = made(templates, was)
    editor = DeviceEditor(templates, existing=device,
                          project={"devices": [device], "settings": {}})
    editor._on_template_selected(model(templates, now))
    return device, editor._collect()


def test_switching_model_leaves_every_command_with_a_code(templates):
    _before, after = swapped(templates, "Captured Controller", "Captured Receiver")
    names = {name for name, *_rest in after["commands"]}
    signalled = set(after.get("signals") or {})
    assert not (names - signalled), f"{len(names - signalled)} commands have no signal"


def test_switching_model_takes_the_new_protocol(templates):
    before, after = swapped(templates, "Captured Controller", "Captured Receiver")
    before_protocols = {signal.get("protocol") for signal in before["signals"].values()}
    after_protocols = {signal.get("protocol") for signal in after["signals"].values()}
    expected = {signal.get("protocol") for signal in
                model(templates, "Captured Receiver")["signals"].values()}
    assert after_protocols != before_protocols, "kept the old model's protocol"
    assert after_protocols == expected


def test_switching_model_keeps_the_id_the_activities_reference(templates):
    """The one thing that must not change: everything else in the project points at
    this device by id."""
    before, after = swapped(templates, "Captured Controller", "Captured Receiver")
    assert after["id"] == before["id"] == "40009001"


def test_a_swapped_device_builds(templates, build):
    _before, after = swapped(templates, "Captured Controller", "Captured Receiver")
    assert build({"devices": [after], "activities": [], "assets": []}).stat().st_size > 0


def test_the_editor_can_say_which_commands_activities_rely_on(templates):
    """So a swap that takes one away can be reported rather than discovered later."""
    from afterglow.gui.device_editor import DeviceEditor
    device = {"id": "40009001", "label": "Media Centre", "type": "MediaCenterPC",
              "commands": [["MyTV", "My TV", "00", "00", None]]}
    project = {"devices": [device], "settings": {}, "activities": [
        {"label": "Watch TV",
         "soft_buttons": [{"label": "My TV", "device": "40009001", "command": "MyTV"}]},
        {"label": "Music",
         "hard_macros": {"Menu": [["command", "40009001", "MyMusic"]]}},
        {"label": "Elsewhere",
         "hard_macros": {"Menu": [["command", "49999999", "NotOurs"]]}},
    ]}
    used = DeviceEditor(templates, existing=device, project=project)._commands_activities_use()
    assert used == {"MyTV": ["Watch TV"], "MyMusic": ["Music"]}
    assert "NotOurs" not in used, "picked up a command belonging to another device"


def test_saving_a_device_adds_no_timing_its_remote_does_not_have(qapp_or_skip):
    """The One's builder uses a few of the timing fields; a save used to write all nine
    at their defaults, which a move to the 900 would take for the owner's."""
    from afterglow import remotes
    from afterglow.gui.device_timing import TimingPage
    fields = remotes.get("harmony-one").interface["timing"]
    page = TimingPage({"power_delay": 2000, "hold_interkey": 80}, fields=fields)
    values = page.values()
    assert set(values) <= set(fields) | {"power_delay", "hold_interkey"}
    assert values["hold_interkey"] == 80                  # what it had, kept
    assert set(TimingPage({}, fields=None).values()) >= {"press_presilence", "hold_interkey"}


def test_a_key_button_opens_its_own_row_after_a_row_above_is_removed(
        qapp_or_skip, monkeypatch):
    """Each key button kept the row number it was made with; after Remove every later
    button opened the picker for the wrong row, and the key went to another command."""
    from afterglow.gui.device_commands import CommandsPage

    page = CommandsPage({"commands": [["A", "A", "", "", None], ["B", "B", "", "", None],
                                      ["C", "C", "", "", None]], "signals": {}})
    opened = []
    monkeypatch.setattr(page, "_open_picker", opened.append)
    page.table.selectRow(0)
    page._remove_selected()
    page.table.cellWidget(1, 4).click()
    page.table.cellWidget(0, 4).click()
    assert [page._row_name(row) for row in opened] == ["C", "B"]


def test_switching_model_keeps_the_device_s_name(templates):
    """The page says the device keeps its name; Change model renamed it to the model."""
    from afterglow.gui.device_editor import DeviceEditor
    device = dict(made(templates, "Captured Controller"), label="Living Room TV")
    editor = DeviceEditor(templates, existing=device,
                          project={"devices": [device], "settings": {}})
    editor._on_template_selected(model(templates, "Captured Receiver"))
    assert editor._collect()["label"] == "Living Room TV"


def test_switching_to_a_model_without_properties_drops_the_old_ones(templates):
    """Change model kept the old model's Advanced properties when the new one has none:
    a disc count stayed with a player that has no changer."""
    from afterglow.gui.device_editor import DeviceEditor
    device = dict(made(templates, "Captured Controller"), properties={"NumDiscs": "5"})
    editor = DeviceEditor(templates, existing=device,
                          project={"devices": [device], "settings": {}})
    new = dict(model(templates, "Captured Receiver"))
    new.pop("properties", None)
    editor._on_template_selected(new)
    assert "NumDiscs" not in (editor._collect().get("properties") or {})


def test_a_model_s_inter_key_delay_is_kept_when_it_is_added(templates):
    """TimingPage.load_template loaded the power and input delays but not the inter-key
    delay (nor the press and hold silences), so _collect wrote the box's 500 ms over a
    Logitech database device's 800."""
    from afterglow.gui.device_wizard import DeviceWizard
    template = dict(model(templates, "Captured Controller"), press_interkey=800,
                    press_presilence=1200, hold_presilence=60, hold_interkey=120)
    wizard = DeviceWizard(templates, project={"devices": [], "settings": {}})
    wizard._on_template_selected(template)
    timing = wizard.page_timing
    assert (timing.inter_key.value(), timing.pre_sil.value(), timing.hold_sil.value(),
            timing.hold_key.value()) == (800, 1200, 60, 120)
    assert wizard._collect()["press_interkey"] == 800


def test_a_timing_longer_than_the_box_offers_survives_a_save(qapp_or_skip):
    """An imported device can carry a longer wait than the editor's box offers - a
    projector's 45 s warm-up. Saving the device for any other reason must not cut it to
    the box's maximum."""
    from afterglow.gui.device_timing import TimingPage
    long = {"power_delay": 45000, "press_interkey": 2500, "inter_device_delay": 40000,
            "input_delay": 31000}
    values = TimingPage(dict(long), fields=None).values()
    for key, value in long.items():
        assert values[key] == value, key


def test_the_650s_pause_between_digits_shows_what_its_build_waits(qapp_or_skip):
    """A 650 device that names no pause is built with every send's own gate, a tenth of
    a second - MyHarmony's 100 ms, which 109 of the 183 devices in Logitech's 37 files
    of this family hold. The editor showed 500 ms, and a save wrote 500 into the device.
    It shows 100, and a device that named none still names none after a save."""
    from afterglow import remotes
    from afterglow.gui.device_timing import TimingPage
    profile = remotes.get("harmony-650")
    page = TimingPage({}, fields=profile.timing_fields, defaults=profile.timing_defaults)
    assert page.inter_key.value() == 100
    assert "press_interkey" not in page.values()
    page.inter_key.setValue(300)
    assert page.values()["press_interkey"] == 300
    kept = TimingPage({"press_interkey": 0}, fields=profile.timing_fields,
                      defaults=profile.timing_defaults)
    assert kept.values()["press_interkey"] == 0


def test_a_remote_whose_build_waits_500_still_shows_500(qapp_or_skip):
    from afterglow import remotes
    from afterglow.gui.device_timing import TimingPage
    profile = remotes.get("harmony-one")
    page = TimingPage({}, fields=profile.timing_fields, defaults=profile.timing_defaults)
    assert page.inter_key.value() == 500
    assert page.values()["press_interkey"] == 500       # saved as it always was


def test_the_700_shares_the_650s_pause_default(qapp_or_skip):
    from afterglow import remotes
    assert remotes.get("harmony-700").timing_defaults == {"press_interkey": 100}
