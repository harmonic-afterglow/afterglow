"""The space bar's measures and limits (space.py, profiles' "space", harmony_pk/ui_memory.py),
and what Flash, Export and every write do with them."""
from __future__ import annotations

import gzip
import io
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from afterglow import prewrite, remotes, space
from afterglow.backends.harmony_pk import ui_memory

FIXTURES = Path(__file__).parent / "fixtures" / "ui_memory"


def _xml(name: str) -> bytes:
    return gzip.decompress((FIXTURES / f"{name}.xml.gz").read_bytes())


# --- the 900's and 1100's memory count, on fixed builds (not rebuilt: the builder's
# savings since change them, the count must not) ------------------------------------

@pytest.mark.parametrize("name, v", [
    # report-2-many-devices.md: the hardware points, as built before the savings
    ("900-real-18", 72_598),          # loads
    ("900-real-19", 76_519),          # loads
    ("900-real-20", 80_529),          # white
    ("900-tiny0-c1-n400", 88_593),    # white
])
def test_900_count_matches_the_hardware_table(name, v):
    assert ui_memory.count(_xml(name), "900") == v


@pytest.mark.parametrize("name, v11", [
    # report-3-1100.md, section 3
    ("1100-r1100-10", 39_552),
    ("1100-t1100-c1-n100", 50_437),
    ("1100-r1100-15", 61_715),
])
def test_1100_count_matches_its_report(name, v11):
    assert ui_memory.count(_xml(name), "1100") == v11


def test_counts_terms():
    terms = ui_memory.counts(_xml("900-real-18"), "900")
    assert (terms["dom"], terms["kept"], terms["objects"]) == (36_514, 14_507, 3_535)


def test_whitespace_text_is_not_a_node():
    assert ui_memory.counts(b"<Root>\n  <A>x</A>\n</Root>")["dom"] == 3


# --- the limits in the profiles -----------------------------------------------------

@pytest.mark.parametrize("remote, kind, true", [
    ("harmony-650", "image", 1_769_472), ("harmony-700", "image", 1_769_472),
    ("harmony-555", "image", 327_680), ("harmony-515", "image", 327_680),
    ("harmony-520", "image", 327_680), ("harmony-525", "image", 327_680),
    ("harmony-550", "image", 327_680), ("harmony-xbox360", "image", 327_680),
    ("harmony-one", "image", 3_735_552), ("harmony-800", "image", 3_735_552),
])
def test_flash_remotes_have_their_true_limit_and_safe_at_97(remote, kind, true):
    (m,) = remotes.get(remote).space["measures"]
    assert (m["id"], m["true"], m["safe"]) == (kind, true, int(true * 0.97))


@pytest.mark.parametrize("name, nodes", [
    # the emulator's 1100 points (ethanol-emu/STATUS.md): r1100-15 loads, as everything
    # up to 43.7k nodes did; the one-activity build is far smaller in nodes than in V11
    ("1100-r1100-10", 26_777),
    ("1100-r1100-15", 42_330),
    ("1100-t1100-c1-n100", 12_892),
])
def test_1100_counts_its_xml_s_nodes(name, nodes):
    assert ui_memory.count(_xml(name), "nodes") == nodes == ui_memory.counts(_xml(name))["dom"]


def test_900_and_1100_limits():
    ninehundred = {m["id"]: m for m in remotes.get("harmony-900").space["measures"]}
    assert (ninehundred["memory"]["safe"], ninehundred["memory"]["true"]) == (76_000, 80_000)
    assert (ninehundred["zip"]["safe"], ninehundred["zip"]["true"]) == (12_000_000, 14_000_000)
    assert (ninehundred["unpacked"]["safe"], ninehundred["unpacked"]["true"]) == (
        32_500 * 1024, 33_523 * 1024)
    eleven = {m["id"]: m for m in remotes.get("harmony-1100").space["measures"]}
    # the 1100: its XML's nodes, a safe limit found in an emulator, and no true limit
    assert eleven["memory"]["safe"] == 36_000 and "true" not in eleven["memory"]
    assert eleven["memory"]["edge"] == 39_000
    assert eleven["memory"]["count"] == "nodes" and eleven["memory"]["basis"] == "emulator"
    assert eleven["zip"] == ninehundred["zip"]
    assert ninehundred["memory"]["count"] == "900" and "basis" not in ninehundred["memory"]


def test_a_bad_space_block_fails_when_the_library_loads():
    with pytest.raises(ValueError, match="unknown space measure"):
        remotes._space("x", {"measures": [{"id": "bananas", "true": 1}]})
    with pytest.raises(ValueError, match="above its true one"):
        remotes._space("x", {"measures": [{"id": "image", "true": 10, "safe": 11}]})
    assert remotes._space("x", None) == {}


def test_a_remote_without_limits_is_not_judged():
    profile = replace(remotes.get("harmony-650"), space={})
    assert space.judge(profile, b"x" * 10_000_000) is None


# --- judging, and the words -----------------------------------------------------------

def _650(n: int):
    return space.judge(remotes.get("harmony-650"), b"x" * n)


def test_zones_and_bar_text():
    under = _650(690_000)
    assert under.zone == space.UNDER and space.bar_text(under.fullest) == "690 KB of 1.72 MB"
    safe = _650(1_716_387)
    assert safe.zone == space.UNDER                 # the safe limit itself is safe
    over = _650(1_741_000)
    assert over.zone == space.OVER_SAFE and space.bar_text(over.fullest) == "Over by 25 KB"
    exact = _650(1_769_472)
    assert exact.zone == space.OVER_SAFE            # the last byte of the area still fits
    past = _650(1_830_000)
    assert past.zone == space.OVER_TRUE
    # the bar does not tell "past the true limit" apart: only the amount grows
    assert space.bar_text(past.fullest) == "Over by 114 KB"


def test_a_small_remote_counts_in_kb():
    report = space.judge(remotes.get("harmony-555"), b"x" * 50_359)
    assert space.bar_text(report.fullest) == "51 of 318 KB"


def test_a_count_is_a_percentage():
    reading = space.Reading("memory", 41_000, 76_000, 80_000)
    assert space.bar_text(reading) == "Memory 54%"          # 53.9: to the nearest
    assert space.bar_text(replace(reading, used=79_000)) == "Over by 4%"


def test_the_fullest_measure_is_the_one_shown():
    report = space.Report((space.Reading("memory", 30_000, 76_000, 80_000),
                           space.Reading("zip", 11_000_000, 12_000_000, 14_000_000),
                           space.Reading("unpacked", 1_000, 33_280_000, 34_327_552)))
    assert report.fullest.kind == "zip"
    assert space.bar_text(report.fullest) == "11.0 of 12.0 MB"


def test_dialog_words_are_plain_ascii_and_name_the_amounts():
    model = "Harmony 650"
    title, heading, body = space.warning(_650(1_741_000), model)
    assert title == "Over the safe size"
    assert "25 KB over the size known to be safe" in heading
    assert "remove at least 25 KB" in body and "1.77 MB" in body
    title, heading, body = space.refusal(_650(1_830_000), model, "flashed")
    assert heading.endswith("so it was not flashed.")
    assert "Remove at least 61 KB to make it fit, or 114 KB" in body
    line = space.refusal_line(_650(1_830_000), model)
    assert "61 KB past the Harmony 650's limit" in line
    for text in (title, heading, body, line):
        assert text.isascii()


def test_a_count_over_its_limit_adds_up_with_the_bar():
    reading = space.Reading("memory", 82_830, 76_000, 80_000)
    assert space.bar_text(reading) == "Over by 9%"
    _title, _heading, body = space.refusal(space.Report((reading,)), "Harmony 900", "flashed")
    assert "It needs 109% of the memory" in body


def test_an_estimated_limit_says_so():
    report = space.Report((space.Reading("memory", 51_000, 42_000, 50_000, True),))
    _title, _heading, body = space.refusal(report, "Harmony 1100", "flashed")
    assert "(estimated)" in body
    report = space.Report((space.Reading("memory", 45_000, 42_000, 50_000, True),))
    _title, _heading, body = space.warning(report, "Harmony 1100")
    assert "estimated" in body


def test_a_measure_with_no_true_limit_only_warns():
    """The 1100: past its safe limit it is asked about, however far past, never refused;
    the words say the limit was found in an emulator."""
    reading = space.Reading("memory", 400_000, 40_000, None, basis="emulator",
                            unit="entries in its configuration file")
    report = space.Report((reading,))
    assert report.zone == space.OVER_SAFE and not report.over(space.OVER_TRUE)
    assert space.refusal_line(report, "Harmony 1100") == ""
    _title, heading, body = space.warning(report, "Harmony 1100")
    assert "emulator" in body and "not yet on a real Harmony 1100" in body
    assert "does not stop you" in body and body.isascii() and heading.isascii()
    assert ("It may still load. The safe size was found in an emulator running the "
            "remote's own software, not yet on a real Harmony 1100, and no hard limit is "
            "known, so Afterglow warns but does not stop you.") in body, body
    assert "(400,000 of 40,000 entries in its configuration file)" in space.bar_tooltip(
        report, "Harmony 1100")


def test_the_1100_is_never_refused_however_big():
    from afterglow.backends.harmony_pk import backend
    xml = _xml("1100-r1100-15")
    payload = _pk_payload(xml, pictures=0)
    profile = remotes.get("harmony-1100")
    report = space.judge(profile, payload)
    memory = next(r for r in report.readings if r.kind == "memory")
    assert memory.used == 42_330 and memory.zone == space.OVER_SAFE
    assert memory.true is None and memory.basis == "emulator"
    prewrite.fits(prewrite.Plan(path=Path("big.ezhex"), payload=payload, profile=profile))
    assert backend.space_used(payload, profile)["memory"] == 42_330


def test_a_space_block_without_a_true_limit_needs_a_safe_one():
    assert remotes._space("x", {"measures": [{"id": "memory", "safe": 5}]})
    with pytest.raises(ValueError, match="needs a true limit"):
        remotes._space("x", {"measures": [{"id": "memory"}]})
    with pytest.raises(ValueError, match="unknown basis"):
        remotes._space("x", {"measures": [{"id": "memory", "safe": 5, "basis": "guess"}]})


# --- what the 900/1100 backend measures ------------------------------------------------

def _pk_payload(xml: bytes, pictures: int = 0) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("userconfig/", b"")
        archive.writestr("userconfig/UserConfiguration.xml", xml)
        for n in range(pictures):
            archive.writestr(f"userconfig/image/p{n}.png", bytes(1500))
    return out.getvalue()


def test_pk_measures_memory_zip_and_unpacked():
    from afterglow.backends.harmony_pk import backend
    xml = _xml("900-real-18")
    payload = _pk_payload(xml, pictures=2)
    used = backend.space_used(payload, remotes.get("harmony-900"))
    assert used["memory"] == 72_598
    assert used["zip"] == len(payload)
    # each file rounded up to a KiB, plus a KiB per file; the folder entry is not a file
    assert used["unpacked"] == (-(-len(xml) // 1024) * 1024 + 1024) + 2 * (2048 + 1024)
    assert backend.space_used(payload, remotes.get("harmony-1100"))["memory"] == \
        ui_memory.counts(xml)["dom"]


# --- every write refuses past the true limit (prewrite) ---------------------------------

def test_prewrite_refuses_past_the_true_limit():
    profile = remotes.get("harmony-650")
    plan = prewrite.Plan(path=Path("big.ezhex"), payload=b"x" * 1_830_000, profile=profile)
    with pytest.raises(prewrite.Refused, match="61 KB past the Harmony 600 / 650 / 665's"):
        prewrite.fits(plan)
    prewrite.fits(replace(plan, payload=b"x" * 1_741_000))     # asked about, not refused


# --- real builds ------------------------------------------------------------------------

@pytest.mark.parametrize("remote", ["harmony-650", "harmony-555"])
def test_a_built_household_is_measured_under_the_safe_size(remote, tmp_path):
    from projects import project_for

    from afterglow.build_service import ConfigBuildService
    project = project_for(remote)
    project["settings"]["out_file"] = str(tmp_path / "out.ezhex")
    artifact = ConfigBuildService(tmp_path, record=False).build_result(project).artifact
    report = space.judge_file(remotes.get(remote), artifact)
    assert report.zone == space.UNDER and 0 < report.fullest.share < 1


def test_a_headless_build_past_the_true_limit_is_refused_and_not_kept(tmp_path, monkeypatch):
    from projects import project_for

    from afterglow.build_service import ConfigBuildService
    small = replace(remotes.get("harmony-650"), space={"measures": [
        {"id": "image", "true": 1000, "safe": 970}]})
    monkeypatch.setattr(remotes, "for_project", lambda _project, *a, **k: small)
    project = project_for("harmony-650")
    out = tmp_path / "out.ezhex"
    project["settings"]["out_file"] = str(out)
    with pytest.raises(space.TooBig, match="past the .* limit") as refused:
        ConfigBuildService(tmp_path, record=False).build_result(project)
    assert refused.value.report.zone == space.OVER_TRUE
    assert not out.exists()


def test_limit_rows_keep_the_place_closest_to_each_maximum():
    from afterglow import limits
    rows = [limits.Limit("commands_per_device", "commands", 120, 255, 'device "AV Receiver"'),
            limits.Limit("commands_per_device", "commands", 250, 255, 'device "TV"'),
            limits.Limit("steps", "steps", 10, 247, 'activity "Watch TV"')]
    shown = space.limit_rows(rows)
    assert {"name": 'Device "TV": commands', "used": 250, "maximum": 255} in shown
    assert len(shown) == 2


def test_a_limit_row_is_named_place_first_as_the_limits_message_names_it():
    """The 650 and 5xx font row is "Font 2" with "different characters in its names"; a
    label's explanation in brackets stays out of the marker's short list."""
    from afterglow import limits
    rows = [limits.Limit("characters_per_font", "different characters in its names", 250,
                         255, "Font 2"),
            limits.Limit("devices", "devices", 3, 255, "The project"),
            limits.Limit("switch_tables", "switch tables (about two an activity)", 9, 255,
                         "The project")]
    names = [row["name"] for row in space.limit_rows(rows)]
    assert names == ["Font 2: different characters in its names", "The project: devices",
                     "The project: switch tables"]


# --- the strip -----------------------------------------------------------------------

def test_the_bar_stays_while_a_long_message_shows(qapp_or_skip):
    from afterglow.gui.status_bar import ProjectStatusBar
    bar = ProjectStatusBar()
    bar.resize(400, 30)
    bar.show()
    bar.show_space(_650(690_000), False, "", "Harmony 650", [])
    long = ("Opened the version saved in Living room-20261212-103105-482113-00.json - "
            "save to keep it")
    bar.showMessage(long)
    assert not bar.space.isHidden() and bar.contents.isHidden()
    assert bar.saved.isVisible()
    assert bar.currentMessage().endswith("...") and bar.currentMessage().isascii()
    assert bar.toolTip() == long
    bar.clearMessage()
    assert not bar.contents.isHidden()
    bar.show_space(None, False, "", "", [])
    assert bar.space.isHidden()


LONGEST = [   # the longest messages the app shows, with real-length names
    "Opened the version saved in harmony-650-overtrue-20261214-103105-482113-00.json - "
    "save to keep it",
    "Updated 123 command(s) and saved - the previous version is in Backups",
    "Library brought over from an earlier version - Help > Show log file lists it",
    "An example theme could not be copied - Help > Show log file says why",
    "The last project, harmony-650-overtrue.json, is not there any more",
    "Could not reopen harmony-650-overtrue.json - File > Open Project says why",
]


def _strip(width: int):
    from afterglow.gui.status_bar import ProjectStatusBar
    bar = ProjectStatusBar()
    bar.show_project({"devices": [{}] * 20, "activities": [{}] * 3},
                     "/p/harmony-650-overtrue.json", remotes.get("harmony-650"), False)
    bar.show_space(_650(1_819_000), False, "", "Harmony 650",
                   [{"name": "Commands on TV", "used": 250, "maximum": 255}])
    bar.resize(width, 30)
    bar.show()
    # laid out before anything is measured: until then the size grip has no place and
    # the room a message has reads 23 pixels more than it is
    from afterglow.qt.QtWidgets import QApplication
    QApplication.processEvents()
    return bar


def _wide():
    """900 pixels, or as much more as this system's font needs for the longest message:
    the longest messages fit whole at 900 in the fonts of Windows, macOS and most Linux
    desktops, but DejaVu Sans (Ubuntu's, so CI's) is wider."""
    bar = _strip(900)
    need = max(bar.fontMetrics().horizontalAdvance(m) for m in LONGEST)
    return bar.width() + max(0, need - bar._room())    # its own width: never under its minimum


@pytest.mark.parametrize("message", LONGEST)
def test_no_message_is_cut_at_900_pixels(qapp_or_skip, message):
    bar = _strip(_wide())
    bar.showMessage(message)
    assert bar.currentMessage() == message
    assert bar.fontMetrics().horizontalAdvance(message) <= bar._room()
    assert not bar.space.isHidden() and not bar.limits.isHidden()


def test_a_narrow_window_shortens_the_message_and_keeps_the_bar(qapp_or_skip):
    from afterglow.qt.QtWidgets import QApplication
    wide = _wide()
    bar = _strip(wide)
    bar.showMessage(LONGEST[0])
    bar.resize(560, 30)                  # made narrower while it shows
    QApplication.processEvents()
    shown = bar.currentMessage()
    assert shown.endswith("...") and shown.isascii() and bar.toolTip() == LONGEST[0]
    assert bar.fontMetrics().horizontalAdvance(shown) <= bar._room()
    assert not bar.space.isHidden()
    bar.resize(wide, 30)                 # and wide again: whole again
    QApplication.processEvents()
    assert bar.currentMessage() == LONGEST[0]


def test_a_resize_keeps_a_message_s_own_time(qapp_or_skip):
    import time

    from afterglow.qt.QtWidgets import QApplication
    bar = _strip(900)
    bar.showMessage(LONGEST[0], 300)
    bar.resize(560, 30)
    QApplication.processEvents()
    deadline = time.monotonic() + 3
    while bar.currentMessage() and time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.02)
    assert bar.currentMessage() == ""


def test_a_long_file_name_is_shortened_in_its_middle(qapp_or_skip):
    from afterglow.gui.status_bar import FILE_WIDTH, ProjectStatusBar
    bar = ProjectStatusBar()
    name = "Living room with the big projector and the old amplifier (copy 3).json"
    bar.show_project({}, f"/p/{name}", None, False)
    shown = bar.file.text()
    assert "..." in shown and shown.startswith("Living") and shown.endswith(".json")
    assert bar.fontMetrics().horizontalAdvance(shown) <= FILE_WIDTH
    assert name in bar.file.toolTip()


def test_a_project_over_a_count_limit_says_why_it_has_no_size(qapp_or_skip):
    from afterglow.gui.space_bar import SpaceBar
    from afterglow.gui.space_meter import OVER_A_LIMIT
    bar = SpaceBar()
    bar.show_report(None, False, OVER_A_LIMIT + 'Device "TV" has 256 commands', "Harmony 650")
    assert bar.text_shown() == "Over a limit"
    assert "Not built" in bar.toolTip() and "see Limits" in bar.toolTip()
    bar.show_report(None, False, "the scaffold is missing", "Harmony 650")
    assert bar.text_shown() == "Not measured"


def test_while_a_measure_runs_the_bar_says_so_whatever_the_last_one_said(qapp_or_skip):
    """A large project's first measure can take a minute: the bar says it is measuring,
    not what an earlier build could not say."""
    from afterglow.gui.space_bar import SpaceBar
    from afterglow.gui.space_meter import OVER_A_LIMIT
    bar = SpaceBar()
    for problem in ("the scaffold is missing", OVER_A_LIMIT + 'Device "TV" has 256', ""):
        bar.show_report(None, True, problem, "Harmony 1100")
        assert bar.text_shown() == "Measuring..."
        assert "can take a minute" in bar.toolTip()
    bar.show_report(None, False, "the scaffold is missing", "Harmony 1100")
    assert bar.text_shown() == "Not measured"


def test_the_popup_carries_the_flash_dialogs_hint(qapp_or_skip):
    from afterglow.gui.space_bar import SpacePopup
    from afterglow.qt.QtWidgets import QLabel
    popup = SpacePopup(None, _650(690_000), [], "Harmony 650")
    texts = [label.text() for label in popup.findChildren(QLabel)]
    assert space.HINTS["image"] in texts


def test_the_limits_marker_shows_only_near_a_maximum(qapp_or_skip):
    from afterglow.gui.space_bar import LimitsMarker
    marker = LimitsMarker()
    assert marker.show_limits([{"name": "Commands on TV", "used": 200, "maximum": 255}]) \
        is False
    assert marker.show_limits([{"name": "Commands on TV", "used": 250, "maximum": 255}])
    assert "Commands on TV - 250 of 255" in marker.toolTip()


def test_on_first_flash_only_a_900_is_measured_as_the_write_builds_its_welcome(tmp_path):
    """The 900 builds its first-time setup only for "always", which is what the write
    rebuilds with on a remote new to Afterglow; the bar and Flash judge that build."""
    import copy

    import projects
    from afterglow import backends, ezhex, welcome
    from afterglow.build_service import ConfigBuildService
    profile = remotes.get("harmony-900")
    project = projects.project_for("harmony-900")
    project["settings"].pop("welcome", None)
    assert welcome.setting(project) == "first"

    def memory(variant, name):
        variant = copy.deepcopy(variant)
        variant["settings"]["out_file"] = str(tmp_path / name)
        artifact = ConfigBuildService(tmp_path, record=False).build_result(variant).artifact
        payload = ezhex.read(Path(artifact).read_bytes()).payload
        return backends.for_profile(profile).space_used(payload, profile)["memory"]

    written = memory(welcome.resolved(project, "always"), "always.ezhex")
    assert memory(welcome.most(project), "judged.ezhex") == written
    assert memory(project, "first.ezhex") < written


@pytest.mark.parametrize("used, safe, said", [
    (11_000, 12_000_000, "11 KB of 12.0 MB"),          # tiny: never "0.0 of 12.0 MB"
    (300, 12_000_000, "1 KB of 12.0 MB"),
    (715_000, 1_720_000, "715 KB of 1.72 MB"),         # mid, under a megabyte
    (1_200_000, 1_720_000, "1.20 of 1.72 MB"),          # mid, both in megabytes
    (1_761_000, 1_720_000, None),                       # over: the bar says by how much
    (48_000, 60_000, "48 of 60 KB"),                    # the 5xx, all in KB
])
def test_a_size_is_written_in_the_unit_its_value_needs(used, safe, said):
    """One rule in the bar and in the window's heading (space.of_safe)."""
    reading = space.Reading("image", used, safe, safe * 2)
    assert space.of_safe(reading) == (said or space.of_safe(reading))
    if said is not None:
        assert space.bar_text(reading) == said
    else:
        assert space.bar_text(reading) == "Over by 41 KB"
        assert space.of_safe(reading) == "1.76 of 1.72 MB"


@pytest.mark.parametrize("used", [145_000, 144_918, 40_000, 39_999, 2_286])
def test_a_count_s_percentage_is_one_number_everywhere(qapp_or_skip, used):
    """The big 1100's heading said 363% and the bar's tooltip 362%: one rounding."""
    from afterglow.gui.space_detail import heading
    from afterglow import space_detail as sd
    reading = space.Reading("memory", used, 40_000, None, unit="entries")
    shown = space.share_shown(reading)
    assert f"{shown}% of what is known to be safe" in space.bar_tooltip(
        space.Report((reading,)), "Harmony 1100")
    b = sd.Breakdown("memory", used, 40_000, None, [], counted=True, unit="entries")
    assert f": {shown}% of what it is known to handle" in heading(b, "Harmony 1100")
    if used > 40_000:
        assert space.bar_text(reading) == f"Over by {int(shown) - 100}%"


@pytest.mark.parametrize("used, safe", [(11_000, 12_000_000), (715_000, 1_720_000),
                                         (1_200_000, 1_720_000), (9_500_000, 12_000_000),
                                         (48_000, 60_000)])
def test_a_size_reads_the_same_in_the_bar_its_tooltip_its_popup_and_the_heading(
        qapp_or_skip, used, safe):
    """The 900's File size said "11 KB of 12.0 MB" in the heading and "11 KB of 12.00 MB"
    in the bar's tooltip: one formatter (space.size, space.of_safe) for all of them."""
    from afterglow import space_detail as sd
    from afterglow.gui.space_bar import SpacePopup
    from afterglow.gui.space_detail import heading
    from afterglow.qt.QtWidgets import QLabel
    reading = space.Reading("zip", used, safe, safe * 2)
    said = space.of_safe(reading)
    assert space.bar_text(reading) == said
    assert f": {said} known to be safe" in space.bar_tooltip(space.Report((reading,)),
                                                             "Harmony 900")
    assert f": {said} known to be safe" in heading(
        sd.Breakdown("zip", used, safe, safe * 2, []), "Harmony 900")
    popup = SpacePopup(None, space.Report((reading,)), [], "Harmony 900")
    assert said in {label.text() for label in popup.findChildren(QLabel)}
    popup.deleteLater()


def test_past_the_measured_edge_the_warning_says_what_happens_there():
    """The 1100 stops being usable at about 39,000 elements in the emulator (it still
    starts; activities cannot be started). Between 36,000 and 39,000 the warning is the
    usual one; past 39,000 it says what happens; neither refuses."""
    def said(used):
        reading = space.Reading("memory", used, 36_000, None, basis="emulator",
                                unit="entries in its configuration file", edge=39_000)
        report = space.Report((reading,))
        assert report.zone == space.OVER_SAFE and space.refusal_line(report, "x") == ""
        return space.warning(report, "Harmony 1100")
    _title, heading, body = said(37_697)          # the tester's own, rebuilt
    assert "stopped working" not in heading + body and "emulator" in body
    _title, heading, body = said(41_096)          # the emulator's test B
    assert heading == ("This configuration is past where the Harmony 1100 stopped "
                       "working in an emulator.")
    assert body.startswith(
        "Safe for a Harmony 1100: up to 100%. This configuration: 115% (41,096 of 36,000 "
        "entries in its configuration file). In an emulator running the remote's own "
        "software, a Harmony 1100 this full starts, but its buttons stop working and no "
        "activity can be started. That happens from about 108% of the safe size, and this "
        "configuration is past it. It has not been tried on a real Harmony 1100 yet, so "
        "Afterglow warns but does not stop you."), body
    assert (heading + body).isascii()
    edge_paragraph = body.split("\n\n")[0]
    assert edge_paragraph.count("emulator") == 1, edge_paragraph


def test_an_edge_outside_the_limits_fails_when_the_library_loads():
    with pytest.raises(ValueError, match="edge outside"):
        remotes._space("x", {"measures": [{"id": "memory", "safe": 10, "edge": 5}]})


def test_the_logitech_built_1100_backup_that_works_on_a_real_remote_gets_no_warning():
    """A tester's 1100 runs a Logitech-built configuration of 35,072 nodes: under the
    safe limit, so the bar is not over it and no warning is shown."""
    profile = remotes.get("harmony-1100")
    safe = next(m for m in profile.space["measures"] if m["id"] == "memory")["safe"]
    assert 35_072 < safe < 39_000


@pytest.mark.parametrize("used, safe, true, unit", [
    (970_000, 40_000, None, "entries in its configuration file"),   # a huge 1100
    (792_680, 76_000, 80_000, ""),                                     # the huge 900
    (82_830, 76_000, 80_000, ""),
])
def test_no_text_asks_to_remove_more_than_all_of_it(used, safe, true, unit):
    """"To get under the safe size, remove at least 2337%" (a big 1100): a removal is
    said in the count's unit or as a share of this configuration, never over 100%."""
    import re
    reading = space.Reading("memory", used, safe, true, unit=unit)
    report = space.Report((reading,))
    texts = [space.warning(report, "Harmony 1100")[2]] if reading.zone == space.OVER_SAFE \
        else [space.refusal(report, "Harmony 900", "flashed")[2],
              space.refusal_line(report, "Harmony 900")]
    for text in texts:
        for asked in re.findall(r"[Rr]emove at least ([^.;]*)", text):
            shares = [int(n) for n in re.findall(r"(\d+)%", asked)]
            assert shares and all(n <= 100 for n in shares), asked
            if unit:
                assert unit in asked


@pytest.mark.parametrize("used, safe, shown", [
    (2_286, 40_000, "5.7"),        # agrees with the parts listed under it
    (1, 40_000, "0.1"), (0, 40_000, "0"),
    (21_400, 40_000, "54"),        # nearest: 53.5 -> 54
    (39_990, 40_000, "99"),        # under is never 100
    (40_000, 40_000, "100"),
    (70_086, 40_000, "176"),       # over: rounded up, never understated
    (40_001, 40_000, "101"),
])
def test_one_rounding_rule_for_a_count_s_percentage(qapp_or_skip, used, safe, shown):
    from afterglow import space_detail as sd
    from afterglow.gui.space_detail import heading
    reading = space.Reading("memory", used, safe, None, unit="entries")
    assert space.share_shown(reading) == shown
    if used <= safe:
        assert space.bar_text(reading) == f"Memory {shown}%"
    else:
        assert space.bar_text(reading) == f"Over by {int(shown) - 100}%"
    assert f"{shown}% of what is known to be safe" in space.bar_tooltip(
        space.Report((reading,)), "Harmony 1100")
    assert f": {shown}% of what it is known to handle" in heading(
        sd.Breakdown("memory", used, safe, None, [], counted=True, unit="entries"),
        "Harmony 1100")


def test_the_warning_gives_the_count_in_its_unit_beside_the_percentage():
    reading = space.Reading("memory", 70_086, 36_000, None, basis="emulator",
                            unit="entries in its configuration file", edge=39_000)
    body = space.warning(space.Report((reading,)), "Harmony 1100")[2]
    assert "This configuration: 195% (70,086 of 36,000 entries in its configuration " \
        "file)." in body
    assert "remove at least 34,086 entries in its configuration file" in body


def test_a_removal_says_at_least_without_about():
    reading = space.Reading("memory", 792_680, 76_000, 80_000)
    body = space.refusal(space.Report((reading,)), "Harmony 900", "flashed")[2]
    assert "at least about" not in body and "Remove at least 90% of it to make it fit" in body


def test_a_size_never_reads_as_the_limit_it_is_not():
    """13 KB used of a 12 MB safe size left "Free, up to the safe size 12.0 MB": the
    whole limit. A size that is not its limit never reads the same as it."""
    assert space.size(12_000_000) == "12.0 MB"
    assert space.size(11_987_000, limit=12_000_000) == "11,987 KB"
    assert space.size(12_004_200, like=12_000_000) == "12,005 KB"     # "X of Y"
    assert space.size(6_000_000, limit=12_000_000) == "6.00 MB"       # far off: as ever
    assert space.size(12_000_000, like=12_000_000) == "12.0 MB"
