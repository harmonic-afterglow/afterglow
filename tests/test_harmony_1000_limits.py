"""The Harmony 1000's size and count limits, judged when a configuration is built
(backends/harmony_1000/capacity.py; afterglow-research/1000-limits-2026-12-14.md).

The backend's limits(project, profile) gives afterglow.limits.Limit rows from the project
alone; a build over any of them is refused (limits.TooMuch), naming each place. Memory and
storage are measured in the built jar (space_used) and judged as every remote's are
(space.py, the profile's "space"). Pictures have no known end and only warn.
"""
import dataclasses
import io
import struct
import zipfile

import pytest

from afterglow import backends, remotes, space
from afterglow import limits as shared
from afterglow.backends.contracts import BuildContext
from afterglow.backends.harmony_1000 import backend, generate
from afterglow.backends.harmony_1000 import capacity as limits
from test_harmony_1000_generate import SCAFFOLD, project, signal

PROFILE = remotes.get("harmony-1000")
NUMBERS = PROFILE.limits
MEMORY, STORAGE = PROFILE.space["measures"]
PICTURES = NUMBERS["pictures"]


def with_memory(**values):
    """The 1000's profile with its memory's limits changed."""
    return dataclasses.replace(PROFILE, space={"measures": [{**MEMORY, **values}, STORAGE]})


def jar(entries: dict[str, bytes | int]) -> bytes:
    """A zip whose entries have these contents, or this many zero bytes (deflated, so a
    big entry is a small jar)."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, body in entries.items():
            archive.writestr(name, bytes(body) if isinstance(body, int) else body)
    return out.getvalue()


def png(width, height) -> bytes:
    return (b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR"
            + struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0) + b"\0" * 4)


def reading(payload, kind, profile=PROFILE):
    return next(r for r in space.judge(profile, payload).readings if r.kind == kind)


def test_the_numbers_are_the_profiles():
    assert (MEMORY["id"], MEMORY["safe"], MEMORY["true"]) == ("memory", 1_620_000, 2_400_000)
    assert (STORAGE["id"], STORAGE["safe"], STORAGE["true"]) == (
        "unpacked", 28_600_000, 29_500_000)
    assert PICTURES["safe"] == 2_400_000
    assert (NUMBERS["devices"], NUMBERS["commands_per_device"], NUMBERS["delay_ms"],
            NUMBERS["activities"]) == (256, 256, 25_500, 60)


# -- memory: the 50 largest screens and the setup -------------------------

def screens(total, setup=40_000, count=60):
    """`count` screens whose 50 largest and the setup come to `total` bytes."""
    each, rest = divmod(total - setup, 50)
    entries = {f"data/menu/S{i}.bin": each + (rest if i == 0 else 0) for i in range(50)}
    entries.update({f"data/menu/small{i}.bin": 10 for i in range(count - 50)})
    entries[limits.SETUP] = setup
    return jar(entries)


@pytest.mark.parametrize("total, zone", [
    (MEMORY["safe"], space.UNDER), (MEMORY["safe"] + 1, space.OVER_SAFE),
    (MEMORY["true"], space.OVER_SAFE), (MEMORY["true"] + 1, space.OVER_TRUE)])
def test_memory_is_judged_at_its_safe_and_true_limit(total, zone):
    found = reading(screens(total), "memory")
    assert (found.used, found.zone) == (total, zone)


def test_between_the_two_memory_limits_the_app_says_what_was_seen_and_where():
    report = space.judge(PROFILE, screens(2_000_000))
    title, heading, body = space.warning(report, "Harmony 1000")
    assert title == "Over the safe size" and "24% more of the remote's memory" in heading
    assert ("in an emulator running the remote's own software a Harmony 1000 worked up to "
            "about 148% of the safe size. Nobody has tested one this full on a real remote."
            ) in body
    assert (title + heading + body).isascii()


def test_past_the_true_memory_limit_the_refusal_says_what_this_remote_would_do():
    report = space.judge(PROFILE, screens(2_500_000))
    _title, _heading, body = space.refusal(report, "Harmony 1000", "flashed")
    assert "run out of memory while its screens are opened, and stop answering" in body
    assert "white screen" not in body                   # the 900's, not this remote's


def test_only_the_50_largest_screens_count_not_how_many():
    assert reading(screens(1_000_000, count=900), "memory").used == 1_000_000


# -- storage: the jar and what is unpacked beside it ----------------------

def storage_jar(unpacked):
    return jar({"image/themes/x/big.png": unpacked, "data/menu/a.bin": 10})


def test_storage_counts_the_jar_and_every_unpacked_file_in_whole_clusters():
    payload = jar({"image/a.png": 1, "sound/b.wav": 1025, "data/SsIr.bin": 10,
                   "data/menu/c.bin": 5000})
    kept = -(-len(payload) // 1024) * 1024
    assert reading(payload, "unpacked").used == kept + 1024 + 2048 + 1024


def storage_at(target):
    """A jar whose storage need is `target` (a whole number of clusters)."""
    picture = target
    for _ in range(5):
        payload = storage_jar(picture)
        used = reading(payload, "unpacked").used
        if used == target:
            return payload
        picture -= used - target
    raise AssertionError("could not reach the target")


# storage is kept in whole 1 KiB clusters: the last count at or under each number, and
# the next one past it
UNDER_SAFE = STORAGE["safe"] // 1024 * 1024
UNDER_MAX = STORAGE["true"] // 1024 * 1024


@pytest.mark.parametrize("target, zone", [
    (UNDER_SAFE, space.UNDER), (UNDER_SAFE + 1024, space.OVER_SAFE),
    (UNDER_MAX, space.OVER_SAFE), (UNDER_MAX + 1024, space.OVER_TRUE)])
def test_storage_is_judged_at_its_safe_and_true_limit(target, zone):
    found = reading(storage_at(target), "unpacked")
    assert (found.used, found.zone, found.estimated) == (target, zone, True)


# -- pictures: pixels drawn at start ---------------------------------------

def pictures_jar(pixels):
    full, rest = divmod(pixels, 320 * 240)
    entries = {f"image/p{i}.png": png(320, 240) for i in range(full)}
    if rest:
        entries["image/rest.png"] = png(rest, 1)
    return jar(entries)


@pytest.mark.parametrize("pixels, warns", [
    (PICTURES["safe"], False), (PICTURES["safe"] + 1, True), (PICTURES["safe"] * 3, True)])
def test_pictures_past_what_is_known_to_work_are_said_and_never_refused(pixels, warns):
    found = limits.pictures(pictures_jar(pixels), PROFILE)
    assert (found["used"], bool(found["message"])) == (pixels, warns)
    if warns:
        assert "untested" in found["message"]
        assert "full-screen (320 x 240)" in found["message"]


def test_picture_sizes_are_read_from_png_gif_bmp_and_jpeg_headers():
    gif = b"GIF89a" + struct.pack("<HH", 30, 20)
    bmp = b"BM" + b"\0" * 16 + struct.pack("<ii", 64, -48)
    jpeg = (b"\xff\xd8" + b"\xff\xe0" + struct.pack(">H", 4) + b"\0\0"
            + b"\xff\xc0" + struct.pack(">HBHH", 11, 8, 240, 320) + b"\0" * 6)
    assert limits.dimensions(png(5, 7)) == (5, 7)
    assert limits.dimensions(gif) == (30, 20)
    assert limits.dimensions(bmp) == (64, 48)
    assert limits.dimensions(jpeg) == (320, 240)
    assert limits.dimensions(b"not a picture") is None


# -- counts ------------------------------------------------------------------

def big_device(count):
    names = [f"Cmd{i}" for i in range(count)]
    return {"id": "big", "label": "Big Receiver", "type": "Amplifier",
            "commands": [[n, n, "", "", None] for n in names],
            "signals": {n: signal(20 + i // 256, i % 256) for i, n in enumerate(names)}}


def with_device(extra):
    out = project()
    out["devices"].append(extra)
    return out


def context(tmp_path, logged=None):
    return BuildContext(root=tmp_path, log=(logged if logged is not None else []).append,
                        find_scaffold=lambda _id, _root: SCAFFOLD)


def build(tmp_path, proj, profile=PROFILE, logged=None):
    return backend.build_project(proj, profile, context(tmp_path, logged))


def over(proj) -> str:
    """What a build of `proj` would refuse, said as the build says it."""
    return shared.message(backend.limits(proj, PROFILE))


def test_the_counts_are_limit_rows_from_the_project_alone():
    proj = with_device(big_device(200))
    proj["devices"][0]["power_delay"] = 20_000
    proj["activities"][0]["enter"].append(["delay", "tv", 12_000])
    found = backends.limits(PROFILE, proj)
    assert all(isinstance(row, shared.Limit) and row.where for row in found)
    by = {(row.key, row.where): row for row in found}
    assert by[("devices", "The project")][2:4] == (3, 256)
    assert by[("activities", "The project")][2:4] == (2, 60)
    assert by[("commands_per_device", 'Device "Big Receiver"')][1:4] == ("commands", 200, 256)
    assert by[("delay_ms", 'The power-on delay of device "Living Room TV"')].used == 20_000
    assert by[("delay_ms", 'A delay in activity "Watch TV"')][2:4] == (12_000, 25_500)
    assert shared.over(found) == []
    assert shared.most(found)["commands_per_device"].used == 200


def test_a_device_of_256_commands_builds(tmp_path):
    build(tmp_path, with_device(big_device(256)))


def test_a_device_of_257_commands_is_refused_by_name(tmp_path):
    with pytest.raises(shared.TooMuch, match=r'Device "Big Receiver" has 257 commands; this '
                                             r"remote holds at most 256\. Remove 1 command "
                                             r"it does not need\."):
        build(tmp_path, with_device(big_device(257)))


def test_a_power_on_delay_of_25_5_s_builds(tmp_path):
    proj = project()
    proj["devices"][0]["power_delay"] = 25_500
    build(tmp_path, proj)


def test_a_power_on_delay_over_25_5_s_is_refused_by_name(tmp_path):
    proj = project()
    proj["devices"][0]["power_delay"] = 30_000
    with pytest.raises(shared.TooMuch,
                       match=r'The power-on delay of device "Living Room TV" has 30,000 ms of '
                             r"waiting; this remote holds at most 25,500\. A Harmony 1000 "
                             r"waits at most 25\.5 s at a time; shorten it by 4\.5 s\."):
        build(tmp_path, proj)


def test_an_input_delay_over_25_5_s_is_refused_by_name(tmp_path):
    proj = project()
    proj["devices"][0]["input_delay"] = 26_000
    with pytest.raises(shared.TooMuch,
                       match='The input delay of device "Living Room TV" has 26,000 ms'):
        build(tmp_path, proj)


def test_a_delay_in_an_activity_over_25_5_s_is_refused_by_name(tmp_path):
    proj = project()
    proj["activities"][0]["enter"].append(["delay", "tv", 40_000])
    with pytest.raises(shared.TooMuch,
                       match='A delay in activity "Watch TV" has 40,000 ms of waiting'):
        build(tmp_path, proj)


def test_a_delay_on_an_activity_button_is_named_by_button():
    proj = project()
    proj["activities"][0]["soft_buttons"].append(
        {"label": "Slow", "macro": [["command", "tv", "Red"], ["delay", "tv", 30_000]]})
    assert over(proj) == ('A delay in activity "Watch TV", button "Slow", has 30,000 ms of '
                          "waiting; this remote holds at most 25,500. A Harmony 1000 waits "
                          "at most 25.5 s at a time; shorten it by 4.5 s.")


def test_60_activities_build_and_61_are_refused(tmp_path):
    build(tmp_path, project(extra_activities=58))
    with pytest.raises(shared.TooMuch, match=r"The project has 61 activities; this remote "
                                             r"holds at most 60\. Remove 1 activity\."):
        build(tmp_path, project(extra_activities=59))


def test_256_devices_are_allowed_and_257_refused():
    def many(count):
        return {"devices": [{"id": str(i), "label": f"D{i}"} for i in range(count)]}
    assert over(many(256)) == ""
    assert over(many(257)) == ("The project has 257 devices; this remote holds at most 256. "
                               "Remove 1 device.")


def test_a_project_over_in_several_places_names_every_one():
    proj = with_device(big_device(300))
    proj["devices"][0]["power_delay"] = 30_000
    said = over(proj)
    assert said.startswith("This project is more than the remote can hold:")
    assert 'Device "Big Receiver" has 300 commands' in said
    assert 'The power-on delay of device "Living Room TV" has 30,000 ms' in said


def test_the_build_service_refuses_before_building(tmp_path):
    from afterglow.build_service import ConfigBuildService
    proj = with_device(big_device(257))
    proj.setdefault("settings", {})["out_file"] = str(tmp_path / "a.ezhex")
    proj["settings"]["remote"] = "harmony-1000"
    with pytest.raises(shared.TooMuch, match='Device "Big Receiver" has 257 commands'):
        ConfigBuildService(SCAFFOLD.parents[3], lambda _m: None).build(proj)
    assert not (tmp_path / "a.ezhex").exists()


# -- the build ----------------------------------------------------------------

def test_a_build_carries_its_counts(tmp_path):
    found = build(tmp_path, project()).validation
    assert {row["key"] for row in found["limits"]} == {"devices", "activities",
                                                       "commands_per_device", "delay_ms"}
    assert found["pictures"]["message"] == ""


def memory_of_the_project():
    payload, _skipped = generate.build(project(), directory=SCAFFOLD)
    return payload, reading(payload, "memory").used


def test_a_build_past_the_true_limit_is_refused_and_writes_nothing(tmp_path):
    _payload, used = memory_of_the_project()
    with pytest.raises(space.TooBig, match="Harmony 1000's limit"):
        build(tmp_path, project(), with_memory(safe=used - 2000, true=used - 1000))
    assert not (tmp_path / "Update.EzHex").exists()
    assert build(tmp_path, project(), with_memory(safe=used - 2000)).artifact.is_file()


def test_a_write_past_the_true_limit_is_refused_before_anything_is_erased():
    payload, _used = memory_of_the_project()
    assert backend.validate_payload(payload, PROFILE)["screens"]
    with pytest.raises(space.TooBig):
        backend.validate_payload(payload, with_memory(safe=900, true=1000))
