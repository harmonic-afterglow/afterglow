"""The shipped data: remote profiles, type vocabulary, properties, icons.

These are the files that decide what the interface can offer. When one of them is wrong
the tool does not crash - it quietly cannot express something, or expresses it as
something else, which is how a donor's DVD player became a television.
"""
import json
from pathlib import Path

import pytest
from conftest import ROOT

LIBRARY = ROOT / "src" / "afterglow" / "library"

from afterglow import preferences, properties, remotes


# remote profiles
# The least a profile has to say about its interface (remotes.INTERFACE).
MINIMAL_INTERFACE = {"tabs": ["devices", "flash"], "device_pages": ["identity", "commands"],
                     "activity_pages": ["identity", "roles"], "settings": ["output_file"],
                     "timing": [],
                     "languages": [["English", "enu"]]}

def test_profiles_load():
    profiles = remotes.load_all()
    assert profiles, "no remote profiles"
    for profile in profiles:
        assert profile.id and profile.model
        assert profile.status in remotes.STATUSES


def test_every_config_is_identified(configs):
    from afterglow import ezhex
    for config in configs:
        header, _s, _z, _c = ezhex._split(config.read_bytes())
        assert remotes.identify(header).skin is not None


def test_a_remote_only_read_is_neither_written_nor_offered_for_building():
    """See docs/harmony_pk/remote-identities.md. A profile that has only been read is not
    a build target and refuses a write; an experimental one is written like a verified
    one, the interface backing the remote up first, unless its profile turns writing off
    (test_writing_off.py)."""
    for profile in remotes.load_all():
        if profile.status == remotes.READ_ONLY:
            with pytest.raises(remotes.NotWritable):
                profile.require_writable()
            with pytest.raises(remotes.NotBuildable):
                profile.require_buildable()
        elif profile.write_off:
            profile.require_buildable()
            with pytest.raises(remotes.NotWritable):
                profile.require_writable()
        else:
            profile.require_writable()


def test_read_only_profile_refuses_to_build_or_write():
    profile = remotes.RemoteProfile(id="x", model="Untried")
    with pytest.raises(remotes.NotBuildable):
        profile.require_buildable()
    with pytest.raises(remotes.NotWritable):
        profile.require_writable()


def test_experimental_profile_can_build_and_write():
    profile = remotes.RemoteProfile(
        id="x", model="In controlled testing", status=remotes.EXPERIMENTAL)
    profile.require_buildable()
    profile.require_writable()


def test_legacy_untested_status_migrates_to_read_only():
    profile = remotes._from_json({
        "schema": remotes.SCHEMA, "interface": MINIMAL_INTERFACE,
        "id": "legacy",
        "model": "Legacy profile",
        "payload": "pk",
        "backend": "harmony-pk",
        "status": "untested",
    })
    assert profile.status == remotes.READ_ONLY


def test_profile_firmware_bounds_are_enforced_for_writes():
    profile = remotes.RemoteProfile(
        id="x", model="Bounded", firmware_min="1.2", firmware_max="1.4")
    assert not profile.identity_mismatches({"firmware": "1.3"}, require_all=True)
    assert "minimum" in profile.identity_mismatches(
        {"firmware": "1.1"}, require_all=True)[0]
    assert "maximum" in profile.identity_mismatches(
        {"firmware": "1.5"}, require_all=True)[0]


def test_an_unshipped_remote_is_still_named_on_import():
    """Dropping the profiles must not make a foreign config unidentifiable rubbish:
    the skin table still says which remote it belongs to."""
    header = b"<INTENDEDVERSION><PROTOCOL>8</PROTOCOL><SKIN>47</SKIN></INTENDEDVERSION>"
    with pytest.raises(remotes.UnknownRemote, match="Harmony 882"):
        remotes.identify(header)


def test_harmony_one_builds_and_is_not_firmware_allowlisted():
    profile = remotes.get("harmony-one")

    assert profile.buildable
    profile.require_buildable()
    profile.require_writable()
    assert profile.payload == "blob"
    assert profile.backend == "harmony-one"
    assert profile.firmware_min is None
    assert profile.firmware_max is None
    assert not profile.identity_mismatches({
        "arch": 12,
        "skin": 54,
        "flash": "0x1F:0xC8",
        "board": "0.5.0",
        "software_type": 0,
        "firmware": "99.99",
    }, require_all=True)


def test_a_flash_chip_is_the_same_chip_however_its_hex_is_written():
    """A tester's One reported its flash as `0x1f:0xc8`; the profile says `0x1F:0xC8`,
    and the first write refused the remote it was built for."""
    profile = remotes.get("harmony-one")
    for flash in ("0x1f:0xc8", "0x1F:0xC8", "1f:c8"):
        assert not profile.identity_mismatches({"flash": flash})
    assert profile.identity_mismatches({"flash": "0x01:0x49"})


def test_verified_profiles_have_a_scaffold():
    from afterglow import paths
    for profile in remotes.load_all():
        if profile.verified:
            assert paths.scaffolds(profile.id).is_dir(), (
                f"{profile.model} is verified but has no scaffold to build from")


def test_profiles_have_unique_identities():
    seen = {}
    for profile in remotes.load_all():
        if profile.skin is None:
            continue
        assert profile.skin not in seen, f"skin {profile.skin} claimed twice"
        seen[profile.skin] = profile.id


# type vocabulary
def test_vocabulary_covers_every_real_config(configs, unpacked):
    """The type lists came from the firmware, so a real config cannot use a type that is
    missing from them. When they were hand-written, five real types were absent and
    editing such a device silently changed what it was."""
    import re
    from afterglow import remotes
    profile = remotes.get("harmony-900")      # the real configs here are all 900s
    DEVICE_TYPES = profile.device_types
    activity_types = {t for _label, t in profile.activity_types} | {"PowerOff"}
    for index, config in enumerate(configs):
        tree = unpacked(config, f"v{index}")
        xml = (tree / "userconfig" / "UserConfiguration.xml").read_text(errors="replace")
        for found in re.findall(r"<Device><Id>\d+</Id><Type>([^<]+)</Type>", xml):
            assert found in DEVICE_TYPES, f"{config.name}: device type {found!r} missing"
        for found in re.findall(r"<Activity><Id>-?\d+</Id><Type>([^<]+)</Type>", xml):
            assert found in activity_types, f"{config.name}: activity type {found!r} missing"


def test_every_type_has_a_readable_name():
    """The interface shows names, not identifiers. `TvDvdVcr` is not a name.

    The firmware has no name table for these - Logitech's friendly names lived on the
    web configurator - so the labels are ours and every type must have one.
    """
    import re
    from afterglow import remotes
    for profile in remotes.load_all():
        for identifier, label in profile.device_types.items():
            assert label, f"{profile.id}: {identifier}"
            # A run-together identifier (`TvDvdVcr`, `SetTopBox`) must have been
            # separated; a single-word one (`Amplifier`) is already readable.
            if re.search(r"[a-z][A-Z]", identifier):
                assert label != identifier, f"{profile.id}: {identifier} is not a name"


def test_type_labels_are_distinct():
    """Two types reading the same in the dropdown is a way to pick the wrong one."""
    from afterglow import remotes
    for profile in remotes.load_all():
        labels = list(profile.device_types.values())
        assert len(labels) == len(set(labels)), profile.id


# properties
def test_property_catalogue_is_well_formed():
    catalogue = properties.catalog()
    assert catalogue[properties.DEVICE] and catalogue[properties.ACTIVITY]
    for scope in (properties.DEVICE, properties.ACTIVITY):
        for name, entry in catalogue[scope].items():
            assert entry["type"] in ("bool", "int", "enum", "text"), name
            if entry["type"] == "bool":
                assert entry.get("casing") in ("lower", "title"), name


def test_boolean_casing_follows_its_scope():
    """Devices write `false`, activities write `False`. The same word in the wrong case
    is a different string to the remote."""
    assert properties.format_value(properties.DEVICE, "AlwaysOn", True) == "true"
    assert properties.format_value(properties.ACTIVITY, "TrainingWheels", True) == "True"


def test_unknown_property_is_still_usable():
    entry = properties.describe(properties.DEVICE, "SomethingNobodyHasSeen")
    assert entry["known"] is False
    assert entry["label"] == "SomethingNobodyHasSeen"


def test_every_device_and_activity_property_is_catalogued(configs, unpacked):
    """Only device and activity properties: the catalogue does not claim to cover the
    config's own metadata (`version`, `ProtocolCacheHash`), the user's settings
    (`LocaleId`, `TimeDisplayFormat`) or per-command timing, which are handled elsewhere.
    """
    import xml.etree.ElementTree as ET
    catalogue = properties.catalog()
    for index, config in enumerate(configs):
        tree = unpacked(config, f"pr{index}")
        root = ET.parse(tree / "userconfig" / "UserConfiguration.xml").getroot()
        for tag, scope in (("Device", "device"), ("Activity", "activity")):
            known = set(catalogue[scope])
            for element in root.findall(tag):
                for prop in element.findall("Properties/Property"):
                    name = prop.attrib.get("name")
                    assert name in known, (
                        f"{config.name}: {scope} property {name!r} is not in "
                        "library/properties.json")


# preferences - each remote's own, defined in its profile
def _900_preferences():
    return preferences.definitions(remotes.get("harmony-900"))


def test_a_preference_maps_to_one_file_each():
    """One setting, one file - and no two settings may claim the same file, on any
    remote. A preference built into the configuration (`compiled`) has none."""
    for profile in remotes.load_all():
        definitions = preferences.definitions(profile).values()
        assert all(("file" in d) != (d.get("compiled") is True) for d in definitions), \
            profile.id
        files = [d["file"] for d in definitions if "file" in d]
        assert len(files) == len(set(files)), profile.id
        for filename in files:
            assert filename.endswith(".dat"), (profile.id, filename)


def test_unset_preferences_are_not_written(tmp_path):
    """A preference the project does not mention must be left alone: the scaffold's
    value is a real remote's value, and replacing it with a guess is worse."""
    (tmp_path / "platformconfig").mkdir()
    written = preferences.apply(str(tmp_path), {"time_format": "Civilian"},
                                remotes.get("harmony-900"))
    assert written == ["system_timeformat.dat"]
    assert not (tmp_path / "platformconfig" / "system_sound.dat").exists()


def test_a_preference_the_remote_does_not_have_is_never_written(tmp_path):
    """Carried in from another remote's project, a setting with no home on this one
    stays out of the build."""
    (tmp_path / "platformconfig").mkdir()
    profile = remotes.get("harmony-900")
    assert preferences.apply(str(tmp_path), {"not_on_this_remote": "1"}, profile) == []


def test_every_preference_has_a_value_to_show():
    """No preference may present as "unset", on any remote.

    A setting the user can see is one the build writes, so each is either a choice
    with a default among its options, or a number with a range.
    """
    for profile in remotes.load_all():
        for key, definition in preferences.definitions(profile).items():
            choices = preferences.choices(definition)
            if choices:
                assert definition["default"] in [v for _label, v in choices], key
            else:
                low, high = preferences.bounds(definition)
                assert low <= int(definition["default"]) <= high, key


def test_theme_values_are_the_firmware_order_not_the_menu_order():
    """A trap worth a test: the remote lists Default, Diode, Tron, Polymer, but
    `GeneralOptions.done_theme()` stores hennessey 0, diode 1, **polymer 2, tron 3**,
    and the artwork is prefixed in a third order again. Reading the values off the
    menu gives two of the four themes the wrong number.
    """
    assert dict(preferences.choices(_900_preferences()["theme"])) == {
        "Default (Hennessey)": "0", "Diode": "1", "Polymer": "2", "Tron": "3"}


def test_backlight_timeout_stays_within_two_digits():
    """The remote parses its own field with `int(text.substr(0, 2))`, so a 3-digit
    timeout reads back truncated and silently changes when that screen is opened."""
    _low, high = preferences.bounds(_900_preferences()["backlight_timeout"])
    assert high <= 99


# icons
def test_icons_cover_the_vocabulary():
    pytest.importorskip("afterglow.qt.QtWidgets")
    from afterglow import remotes
    from afterglow.gui import icons
    if not icons.have_artwork():
        pytest.skip("icon artwork not extracted")
    for profile in remotes.load_all():
        assert icons.missing(list(profile.device_types)) == [], profile.id
        assert icons.missing([t for _label, t in profile.activity_types]) == [], profile.id


def test_each_remote_has_a_picture_of_its_own_for_every_type():
    """A Harmony One or 800 draws its own icons, not the 900's: the profile names them,
    one per type it offers, and the stand-in it draws for a type it has none for."""
    from afterglow import remotes
    for profile in remotes.load_all():
        folder, fallback = profile.type_icons
        if folder is None:                  # a remote that draws none: the 650, 700
            continue
        without = (profile.interface.get("type_icons") or {}).get("without", [])
        for name in profile.device_types:
            assert (folder / "devices" / f"{name}.png").is_file() != (name in without), (
                profile.id, name)
        for _label, name in profile.activity_types:
            assert (folder / "activities" / f"{name}.png").is_file() != (name in without), (
                profile.id, name)
        if fallback:
            assert (folder / f"{fallback}.png").is_file(), profile.id
    assert remotes.get("harmony-one").type_icons[0].parts[-4:] == (
        "scaffolds", "harmony-one", "images", "icons")
    assert remotes.get("harmony-800").type_icons[0].parts[-4:] == (
        "scaffolds", "harmony-800", "images", "icons")


def test_the_interface_shows_the_project_s_remote_s_icons():
    pytest.importorskip("afterglow.qt.QtWidgets")
    from afterglow import remotes
    from afterglow.gui import icons
    if not icons.have_artwork():
        pytest.skip("icon artwork not extracted")
    one, nine = remotes.get("harmony-one"), remotes.get("harmony-900")
    own = one.type_icons[0]
    assert icons.artwork_for("Television", one) == own / "devices" / "Television.png"
    assert icons.artwork_for("VirtualDvd", one) == own / "activities" / "VirtualDvd.png"
    assert icons.artwork_for("Television", nine) == icons.ARTWORK / "devices" / "Television.png"
    assert icons.artwork_for("Television") == icons.ARTWORK / "devices" / "Television.png"
    # no type: the One draws its generic icon, the 900 nothing
    assert icons.artwork_for("", one) == own / "activities" / "VirtualGeneric.png"
    assert icons.artwork_for("", nine) is None
    # button glyphs are the 900's and 1100's whichever remote it is
    assert icons.artwork_for("myTV", one) == icons.ARTWORK / "buttons" / "myTV.png"


def test_button_glyphs_are_available():
    pytest.importorskip("afterglow.qt.QtWidgets")
    from afterglow.gui import icons
    if not icons.have_artwork():
        pytest.skip("icon artwork not extracted")
    buttons = list((icons.ARTWORK / "buttons").glob("*.png"))
    assert len(buttons) > 50, "the button glyph set looks incomplete"


# library data
def test_library_files_are_valid_json():
    """Every shipped library file parses. Remote profiles are always present; the rest
    of the library is generated on import and is empty here."""
    seen = 0
    for folder in ("protocols", "devices", "captures", "remotes"):
        for path in (LIBRARY / folder).glob("*.json"):
            json.loads(path.read_text())
            seen += 1
    assert seen, "no library files were checked at all"


def test_device_definitions_reference_a_real_protocol():
    from afterglow.backends.harmony_pk import protocol_json
    catalogue = protocol_json.catalog()
    by_file = {path.name for path in (LIBRARY / "protocols").glob("*.json")}
    devices = sorted((LIBRARY / "devices").glob("*.json"))
    if not devices:
        pytest.skip("no devices are shipped; the library is generated on import")
    for path in devices:
        spec = json.loads(path.read_text())
        reference = spec.get("protocol", "")
        assert reference in by_file or reference in catalogue, (
            f"{path.name} references {reference!r}, which is not in the protocol library")


def test_the_builder_refuses_an_activity_type_the_remote_lacks():
    """An invented type is written into the config and the activity simply does not
    work; nothing about the build says so. The reference config carried
    `VirtualMusicOther` for a while, which does not exist."""
    from afterglow.backends.harmony_pk.builder.activities import _check_activity_type
    with pytest.raises(ValueError, match="does not have"):
        _check_activity_type("VirtualMusicOther", "Listen to Music")
    _check_activity_type("VirtualMusicServer", "Listen to Music")


def test_the_builder_refuses_an_icon_the_remote_lacks():
    """An <Icon> names a glyph in the remote's own set. A name it does not have draws
    nothing, so the button looks broken rather than plain."""
    from afterglow.backends.harmony_pk.builder.activities import _check_icon, _known_icons
    if not _known_icons():
        pytest.skip("icon artwork not extracted")
    with pytest.raises(ValueError, match="does not have"):
        _check_icon("down", "Blinds Down")
    _check_icon("stop", "Stop")


def test_an_icon_differing_only_in_case_is_the_same_icon():
    """Logitech's own configurations ask for `subtitle`; the artwork is `Subtitle`. Eight
    of one owner's eleven backups could not be rebuilt after importing them."""
    from afterglow.backends.harmony_pk.builder.activities import _check_icon, _known_icons
    if "Subtitle" not in _known_icons():
        pytest.skip("icon artwork not extracted")
    _check_icon("subtitle", "Subtitles")
    _check_icon("SUBTITLE", "Subtitles")


def test_the_scaffold_is_found_from_anywhere():
    """It is looked for beside the package and up from the caller's root. Passing a
    directory inside the package sent the search into afterglow/gui and reported a
    missing scaffold that was present all along."""
    import tempfile
    from pathlib import Path
    from afterglow.build_service import find_scaffold
    inside_the_package = ROOT / "src" / "afterglow" / "gui"
    assert inside_the_package.is_dir(), "this test stopped covering the case it names"
    # A directory with no scaffold anywhere above it. `Path("/tmp")` was hardcoded,
    # which on Windows is a "C:/tmp" that need not exist at all.
    for start in (ROOT, inside_the_package, Path(tempfile.gettempdir())):
        assert find_scaffold("harmony-900", start) is not None, start
    assert find_scaffold("harmony-900") is not None          # no root at all
    assert find_scaffold("no-such-remote", ROOT) is None


def test_remote_settings_are_shown_and_editable(qapp_or_skip):
    """Theme, backlight, sound and the rest are the remote's own settings.

    These were locked for most of this project's life, because a configuration carrying
    different values was flashed and the remote went on using its own. The cause was
    ours: we shipped `platformconfig/system_*.dat` mode 0600, a mode copied off a dump.
    On a remote those files are 0600 *and owned by `data_srv`*; the ones we ship are
    extracted by the update manager as root, and `data_srv` runs as nobody - so it could
    neither read nor write them, failed every save with EACCES, and used built-in
    defaults on every boot.

    Shipping 0666 fixes it, confirmed on hardware: a config built with
    `backlight_level=35` was flashed and the remote came back reporting 35.
    """
    from afterglow import preferences
    from afterglow.gui.tabs import SettingsTab

    tab = SettingsTab({"settings": {}})
    for key in preferences.definitions(remotes.get("harmony-900")):
        assert key in tab.prefs, f"{key} disappeared from the interface"
        assert tab.prefs[key].isEnabled(), f"{key} is still locked"
    # The things that do work must stay editable.
    for widget in (tab.out_file, tab.first_name, tab.last_name,
                   tab.locale, tab.add_blaster_btn):
        assert widget.isEnabled()


def test_an_imported_configs_settings_are_kept(qapp_or_skip, a_config, unpacked):
    """Locked does not mean discarded: what a configuration carries has to survive
    being opened and saved, or importing would quietly erase it."""
    from afterglow.gui.tabs import SettingsTab
    from afterglow.importer import build_project

    project = build_project(str(unpacked(a_config)))
    original = {k: v for k, v in project["settings"].items()
                if k in ("theme", "sound", "time_format", "backlight_level",
                         "large_font", "child_lock", "backlight_timeout")}
    if not original:
        pytest.skip("this config carries no remote settings")
    tab = SettingsTab(project)
    tab.refresh()
    tab.save()
    for key, value in original.items():
        assert project["settings"][key] == value, f"{key} changed on save"


@pytest.mark.parametrize("remote", ["harmony-one", "harmony-800"])
def test_a_translation_is_offered_because_its_file_is_there(remote):
    """No list to keep in step: a remote whose words Afterglow writes offers every
    `locale/<language>.po` beside its backend, and builds in it - Cyrillic included,
    which the small slots' face lacks and its regular face draws."""
    import importlib

    from afterglow import backends, remotes
    from test_harmony_one_activities import PROJECT

    profile = remotes.get(remote)
    assert "bg" in backends.translations(profile)
    assert "en" not in backends.translations(profile), "English is the base, not a choice"
    assert backends.translations(remotes.get("harmony-900")) == ()
    generate = importlib.import_module(f"afterglow.backends.{profile.backend.replace('-', '_')}.generate")
    built = generate.build({**PROJECT, "settings": {"locale": "bg"}})
    assert built["image"] and not built["skipped"]


def test_every_remote_with_translators_files_offers_what_is_put_there(monkeypatch):
    """A backend with a locale folder tells Remote Settings which languages are in it: the
    600, 650, 665 and 700 built in them, and never offered one."""
    import importlib

    from afterglow import backends, remotes
    asked = set()
    for profile in remotes.load_all():
        package = importlib.import_module(backends.for_profile(profile).__name__.rpartition(".")[0])
        if (Path(package.__file__).parent / "locale").is_dir():
            catalogue = importlib.import_module(f"{package.__name__}.catalogue")
            monkeypatch.setattr(catalogue, "translations", lambda: ["fr"])
            assert backends.translations(profile) == ("fr",), profile.id
            assert "language" in profile.settings_fields, profile.id
            asked.add(profile.id)
    assert {"harmony-650", "harmony-700", "harmony-one", "harmony-688"} <= asked


@pytest.mark.parametrize("header", [
    b"", b"junk", b"<INTENDEDVERSION><PROTOCOL>14</PROTOCOL></INTENDEDVERSION>"])
def test_a_header_that_names_no_model_is_no_remote(header):
    """Stating nothing conflicts with no profile; it used to come out as the first one,
    a Harmony 900. A payload is then asked what it is instead."""
    with pytest.raises(remotes.UnknownRemote):
        remotes.identify(header)
    from afterglow import ezhex, payloads
    assert ezhex.backend_for(header, b"GSPM and then some") is payloads.get("blob")


def _library_with_the_one(tmp_path):
    import shutil
    one = remotes.LIBRARY / "harmony-one"
    shutil.copytree(one, tmp_path / "harmony-one")
    return tmp_path


def test_a_drawing_that_cannot_be_drawn_from_is_a_grid_not_a_crash(tmp_path):
    library = _library_with_the_one(tmp_path)
    (library / "harmony-one" / "art.json").write_text('{"view": [0, 0, 1, 1]}')
    profile = remotes.get("harmony-one", library)
    assert profile.art is None and profile.hard_key_art is None


def test_profiles_are_read_again_when_a_file_changes(tmp_path):
    import json
    library = _library_with_the_one(tmp_path)
    assert remotes.get("harmony-one", library).model == "Harmony One"
    path = library / "harmony-one" / remotes.PROFILE
    data = json.loads(path.read_text())
    data["model"] = "Harmony One (renamed)"
    path.write_text(json.dumps(data))
    assert remotes.get("harmony-one", library).model == "Harmony One (renamed)"
