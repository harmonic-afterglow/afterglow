"""The Harmony 890 and 895: the 880's configuration in architecture 10's container
(backends/harmony_880/arch10*.py), its rules, and what goes through the wireless extender.

The images here are builds. The owners' files are in configs/890/, which is not in the
repository: those tests skip without them.
"""
from __future__ import annotations

import io
import struct
import zipfile

import pytest

from afterglow import backends, ezhex, importer, ir_signal, problems, project_devices, remotes
from afterglow.backends.harmony_880 import (
    arch10, arch10_building, arch10_reading, backend, container, gspm, keys, rules)
from afterglow.build_service import ConfigBuildService
from conftest import ROOT, donors_of
from test_harmony_880_build import ARCH_10, OURS, household, made, read

FILES = sorted((ROOT / "configs" / "890").glob("*.ezhex"))
needs_configs = pytest.mark.skipif(not FILES, reason="no arch-10 configurations in configs/890")
SEND, WAIT = arch10_reading.SENDS, arch10_reading.WAITS
OF_EXTENDER = arch10_reading.SEND_TO_EXTENDER
LEAD = bytes(range(0x41, 0x41 + arch10.ENTRY_LEAD))      # made up


@pytest.fixture(scope="module")
def plain() -> bytes:
    return made(household("harmony-890"))["image"]


def broken(payload: bytes, change) -> list[str]:
    layout = arch10.read(payload)
    change(layout)
    return rules.broken(arch10.rewrite(layout))


def slot(layout, kind: str) -> container.Block:
    return layout.of(kind)[0]


# --- the container

def test_the_header_says_which_container_it_is(plain):
    assert arch10.is_one(plain) and not arch10.is_one(made(household())["image"])
    assert gspm.MAGIC == plain[:4] and plain[-4:] == gspm.END_MARKER
    with pytest.raises(ValueError):
        container.read(plain)
    with pytest.raises(ValueError, match="not a configuration of architecture 10"):
        arch10.read(made(household())["image"])


@pytest.mark.parametrize("change, said", [
    (lambda data: data[:-5] + b"X" + data[-4:], "checksum"),
    (lambda data: data[:-1], "end vector"),
    (lambda data: data[:arch10.BUTTON_MAP_OFFSET] + b"XLWL"
     + data[arch10.BUTTON_MAP_OFFSET + 4:], "WLWL"),
    (lambda data: arch10.seal(data[:gspm.SECTION_INDEX + 36] + bytes(4)
                              + data[gspm.SECTION_INDEX + 40:-gspm.TRAILER_SIZE]),
     "slot 9 points outside")])
def test_a_damaged_image_is_refused(plain, change, said):
    with pytest.raises(ValueError, match=said):
        arch10.validate(change(plain))


def test_zeros_after_the_end_are_the_readers_and_anything_else_is_not(plain):
    assert arch10.without_padding(plain + bytes(700)) == plain
    assert backend.validate_payload(plain + bytes(700), remotes.get("harmony-890"))
    assert arch10.without_padding(plain + b"\0\1") == plain + b"\0\1"
    with pytest.raises(ValueError):
        backend.validate_payload(plain + b"\0\1", remotes.get("harmony-890"))


def test_the_archive_is_one_any_program_opens(plain):
    held = zipfile.ZipFile(io.BytesIO(slot(arch10.read(plain), "archive").fields["data"]))
    assert held.testzip() is None and held.namelist() == ["MetaData.xml"]
    assert held.read("MetaData.xml") == arch10_building.ARCHIVE


def test_variables_have_their_starting_values_in_one_block_of_memory(plain):
    layout = arch10.read(plain)
    size, fixed = arch10.MEMORY[19]
    memory = slot(layout, "memory").fields["data"]
    assert len(memory) == size and memory.endswith(fixed)
    records = [layout.blocks[(at, "variable")].fields
               for at in slot(layout, "variables").fields["targets"]]
    assert [entry["place"] for entry in records][:3] == [0, 1, 2]
    assert sum(entry["width"] for entry in records) == records[-1]["place"] + records[-1]["width"]
    assert [entry["width"] for entry in records].count(2) == 1
    places = [block.fields["places"] for block in layout.of("parameters")
              if "places" in block.fields]
    assert [struct.unpack_from("<H", memory, place - arch10.MEMORY_FROM)[0]
            for place in places[0]] == [38, 38, 20, 20, 26, 26]


def test_a_build_names_no_owner_and_keeps_no_extenders_commands(plain):
    layout = arch10.read(plain)
    assert slot(layout, "extender table").fields["targets"] == []
    numbers = [layout.blocks[(at, "variable")].fields["id"]
               for at in slot(layout, "variables").fields["targets"]]
    assert max(numbers) <= len(household()["devices"])   # the device's place, no account's number


# --- the rules

def test_an_image_of_either_container_is_held_to_its_own_rules(plain):
    assert rules.broken(plain) == []
    layout = arch10.read(plain)
    assert len(layout.of("identity")) == 1
    assert backend.validate_payload(plain, remotes.get("harmony-890"))["kind"] == "tptp"
    with pytest.raises(ValueError, match="for skin 19, and the Harmony 895 is skin 23"):
        backend.validate_payload(plain, remotes.get("harmony-895"))


def test_a_remote_starts_in_eleven_ways_and_none_switches_it_off(plain):
    def starts(layout):
        header = slot(layout, "header").fields["sections"]
        return layout.blocks[(header[arch10.SECTION_OF["actions"]], "actions")].fields["atoms"]
    assert len(starts(arch10.read(plain))) == arch10_building.STARTS

    def off(layout):
        starts(layout)[1] = rules.POWER_DOWN
    assert "what it starts with switches the remote off" in broken(plain, off)


def test_a_variable_outside_its_memory_is_refused(plain):
    def moved(layout):
        layout.of("variable")[30].fields["place"] += 1
    assert any("is not where the one before it ends" in line for line in broken(plain, moved))

    def higher(layout):
        memory = slot(layout, "memory").fields
        flag = next(block.fields for block in layout.of("variable") if block.fields["place"] > 30
                    and block.fields["width"] == 1 and block.fields["highest"] < 0xFF)
        at = flag["place"] - arch10.MEMORY_FROM
        memory["data"] = memory["data"][:at] + b"\xff" + memory["data"][at + 1:]
    assert any("more than it can be" in line for line in broken(plain, higher))


def test_a_parameter_that_leads_out_of_the_memory_is_refused(plain):
    def lost(layout):
        entry = next(block for block in layout.of("parameters") if "places" in block.fields)
        entry.fields["places"][0] = 5
    assert any("place 5 of the memory" in line for line in broken(plain, lost))


# --- the wireless extender

def behind_the_extender(payload: bytes, unused: int = 0) -> bytes:
    """A build with every command its devices are sent given to an extender, as an owner's
    file has them: the codes gone, an entry for each in the extender's table. ``unused``
    entries are on no key."""
    layout, entries = arch10.read(payload), {}

    def given(operand, opcode):
        if opcode not in (SEND, WAIT):
            return operand, opcode
        return entries.setdefault((operand, opcode), len(entries)), OF_EXTENDER
    for block in layout.blocks.values():
        fields = block.fields
        if block.kind == "actions":
            fields["atoms"] = [given(*atom) for atom in fields["atoms"]]
        elif block.kind.endswith("bindings"):
            rows = []
            for *tag, low, high, opcode in fields["rows"]:
                operand, opcode = given(low | high << 8, opcode)
                rows.append((*tag, operand & 0xFF, operand >> 8, opcode))
            fields["rows"] = rows
        elif block.kind == "variable":
            fields["transitions"] = [(*tag, *given(operand, opcode))
                                     for *tag, operand, opcode in fields["transitions"]]
    for number in range(unused):
        entries[(0xF0 + number, SEND)] = len(entries)
    body = bytearray(arch10.rewrite(layout)[:-gspm.TRAILER_SIZE])
    leads = []

    def add(raw):
        body.extend(raw)
        return len(body) - len(raw) + arch10.ORIGIN
    for code in entries:
        start = len(body) + arch10.ORIGIN
        add(arch10._write_entry({"lead": LEAD, "self": start, "kind": 1, "times": (0, 0),
                                 "codes": [code]}))
        leads.append(start + arch10.ENTRY_LEAD)
    for kind, fields in (("extender table", {"targets": leads}), ("device table", {"targets": []})):
        at = add(arch10.FORM.kinds[kind][1](fields))
        struct.pack_into("<I", body, gspm.SECTION_INDEX + 4 * arch10.SECTION_OF[kind],
                         gspm.BASE + at)
    return arch10.seal(bytes(body))


@pytest.fixture(scope="module")
def extended(plain):
    return behind_the_extender(plain, unused=2)


def test_an_extenders_commands_are_read_and_written_again(extended):
    layout = arch10.read(extended)
    assert layout.refused == {} and arch10.rewrite(layout) == extended
    entry = layout.of("extender entry")[0].fields
    assert entry["lead"] == LEAD and len(entry["codes"]) == 1


def test_a_device_behind_the_extender_opens_with_its_names_and_keys(extended, plain, tmp_path):
    direct, _notes = read(plain, "harmony-890", tmp_path / "a")
    project, notes = read(extended, "harmony-890", tmp_path / "b")
    assert [entry["label"] for entry in project["devices"]] == [
        entry["label"] for entry in direct["devices"]]
    for entry, sent in zip(project["devices"], direct["devices"]):
        project_devices.validate(entry)
        # the ones with a name: a command on no key is called by its number, which differs
        named = {name for name in entry["signals"] if not name.startswith("Command ")}
        assert named and named <= set(sent["signals"])
        assert all(ir_signal.through_extender(signal) for signal in entry["signals"].values())
    assert [entry["label"] for entry in project["activities"]] == [
        entry["label"] for entry in direct["activities"]]
    assert any("Living Room TV" in note and "cannot send to yet" in note for note in notes)
    assert any(note.startswith("2 more command(s) the extender has") for note in notes)
    assert all(note.isascii() for note in notes)


def test_what_an_extender_is_told_first_is_never_in_the_project(extended, tmp_path):
    """The bytes may say whose network it is."""
    project, notes = read(extended, "harmony-890", tmp_path)
    said = repr((project, notes))
    assert LEAD.hex() not in said and repr(LEAD)[2:-1] not in said


def test_nothing_is_built_of_devices_only_an_extender_reaches(extended, tmp_path):
    project, _notes = read(extended, "harmony-890", tmp_path)
    project["settings"].update(remote="harmony-890", out_file=str(tmp_path / "x.ezhex"))
    with pytest.raises(problems.Problem) as raised:
        ConfigBuildService(tmp_path).build(project)
    assert "cannot send" in str(raised.value) and "wireless extender" in str(raised.value)
    # with no power or input to miss, all of it is said at once
    for entry in project["devices"]:
        for key in ("power_cmd", "power_on_cmd", "power_off_cmd", "inputs", "control_states"):
            entry.pop(key, None)
    with pytest.raises(problems.Problem, match="would do nothing: the Harmony 890 cannot send"):
        ConfigBuildService(tmp_path).build(project)
    assert not (tmp_path / "x.ezhex").exists()


def test_a_build_names_each_device_whose_commands_it_leaves_out(extended, plain, tmp_path):
    project, _notes = read(plain, "harmony-890", tmp_path / "a")
    behind, _notes = read(extended, "harmony-890", tmp_path / "b")
    project["devices"][2]["signals"] = {
        name: next(iter(behind["devices"][2]["signals"].values()))
        for name in project["devices"][2]["signals"]}
    label = project["devices"][2]["label"]
    for key in ("power_cmd", "power_on_cmd", "power_off_cmd", "inputs"):
        project["devices"][2].pop(key, None)
    project["settings"].update(remote="harmony-890", out_file=str(tmp_path / "x.ezhex"))
    said = []
    ConfigBuildService(tmp_path, said.append).build(project)
    assert any(line.startswith(f"'{label}' can do nothing in this build") and
               "wireless extender" in line for line in said), said
    assert (tmp_path / "x.ezhex").exists()


def test_the_editor_says_which_commands_go_through_the_extender(qapp_or_skip, extended, tmp_path):
    from types import SimpleNamespace

    from afterglow.gui.device_commands import CommandsPage
    project, _notes = read(extended, "harmony-890", tmp_path)
    profile = remotes.get("harmony-890")
    signal = next(iter(project["devices"][0]["signals"].values()))
    assert "extender" in backend.capability(signal, profile)["reason"]
    said = CommandsPage._cannot_send(SimpleNamespace(_remote=profile), signal)
    assert "goes through the wireless extender" in said and "900" not in said


# --- the profiles

@pytest.mark.parametrize("remote", ARCH_10)
def test_they_say_that_nothing_built_for_them_has_run_and_are_not_written(remote):
    profile = remotes.get(remote)
    assert profile.status == remotes.EXPERIMENTAL and profile.tried == remotes.NOWHERE
    assert "no build has run on a real one or in an emulator" in profile.notes
    assert "assistant" not in profile.settings_fields
    with pytest.raises(remotes.NotWritable, match="does not write to the Harmony 89"):
        profile.require_writable()
    profile.require_buildable()


def test_the_assistant_an_880_has_is_not_built_for_an_890(tmp_path):
    project = household("harmony-890", remote_assistant=True)
    found, _notes = read(made(project)["image"], "harmony-890", tmp_path)
    assert "remote_assistant" not in found["settings"]


# --- real configurations

@needs_configs
@pytest.mark.parametrize("path", FILES, ids=lambda path: path.stem)
def test_a_real_configuration_is_read_whole_and_written_again(path):
    payload = arch10.without_padding(ezhex.read(path.read_bytes()).payload)
    layout = arch10.read(payload)
    assert (layout.unread_bytes, dict(layout.refused)) == (0, {})
    assert arch10.rewrite(layout) == payload


def _real():
    return [(remote, path) for remote in ARCH_10 for path in donors_of(remote)]


@needs_configs
@pytest.mark.parametrize("remote, path", _real())
def test_a_real_configuration_opens_with_every_command_accounted_for(
        remote, path, tmp_path, monkeypatch):
    monkeypatch.setenv("AFTERGLOW_HOME", str(tmp_path))
    result = importer.import_file(path)
    profile = remotes.get(remote)
    assert result.project["settings"]["remote"] == remote
    assert result.project["devices"] and result.project["activities"]
    for entry in result.project["devices"]:
        project_devices.validate(entry)
        for signal in entry["signals"].values():
            assert ir_signal.through_extender(signal) \
                or backends.for_profile(profile).capability(signal, profile)["supported"]
    layout = backend.read_layout(ezhex.read(open(path, "rb").read()).payload)
    if slot(layout, "extender table").fields["targets"]:
        assert any("wireless extender" in note for note in result.warnings)
    leads = {block.fields["lead"].hex() for block in layout.of("extender entry")}
    assert not any(lead in repr(result) for lead in leads)
    assert keys.SKINS[OURS[remote]].name == profile.model
