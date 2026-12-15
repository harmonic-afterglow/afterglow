"""What takes the space (space_detail.py and the backends' accounting): the parts add up to
the bar's own number for the same build, every level down, and each owner is the project's
device or activity."""
from __future__ import annotations

import base64
import contextlib
import io

import pytest

import projects
from afterglow import remotes, space, space_detail, welcome
from afterglow.build_service import ConfigBuildService

# a 2x2 PNG, enough for a favourite's logo
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAFklEQVR4nGP8z8DAwMDAxMDAwMDAAAANHQEDasKb6QAAAABJRU5ErkJggg==")


def _breakdown(project, root):
    with contextlib.redirect_stdout(io.StringIO()):
        return {b.measure: b for b in space_detail.breakdown(project, root)}


def _bar(project, root):
    """The bar's number, measured as the space meter measures it."""
    import copy
    variant = copy.deepcopy(welcome.most(project))
    variant["settings"]["out_file"] = str(root / "bar.ezhex")
    with contextlib.redirect_stdout(io.StringIO()):
        artifact = ConfigBuildService(root, record=False).build_result(variant).artifact
    return {r.kind: r.used for r in space.judge_file(remotes.for_project(project),
                                                        artifact).readings}


def _owned_keys(project):
    return ({("device", str(d["id"])) for d in project["devices"]}
            | {("activity", str(a["id"])) for a in project["activities"]})


@pytest.mark.parametrize("remote", ["harmony-650", "harmony-700", "harmony-900",
                                    "harmony-1100"])
def test_the_parts_add_up_to_the_bar_every_level_down(remote, tmp_path):
    project = projects.project_for(remote)
    for i, activity in enumerate(project["activities"]):
        activity.setdefault("id", f"act{i}")
    split = _breakdown(project, tmp_path)
    bar = _bar(project, tmp_path)
    assert set(split) == set(bar)
    for measure, b in split.items():
        assert b.used == bar[measure]
        assert sum(p.size for p in b.parts if p.kind != space_detail.FREE) == b.used
        for top in b.parts:
            for part in top.walk():
                if part.children:
                    assert sum(c.size for c in part.children) == part.size, part.name
        free = [p for p in b.parts if p.kind == space_detail.FREE]
        assert free and free[0].size == b.safe - b.used
        # every owner row is one of the project's, and each of them has its row
        keys = {p.key for p in b.parts if p.kind in space_detail.OWNED}
        assert keys == _owned_keys(project)
        assert b.left_out == sum(p.size for p in b.parts
                                 if p.kind in (space_detail.FIXED, space_detail.OTHER))


def test_only_the_remotes_whose_builds_can_be_split_offer_it():
    able = {p.id for p in remotes.load_all() if space_detail.available(p)}
    assert {"harmony-650", "harmony-700", "harmony-900", "harmony-1100"} <= able
    assert not able & {"harmony-one", "harmony-800", "harmony-555"}


def _with_logos(remote, root):
    """The test household with favourites' logos: one picture only "watch" uses, and one
    both "watch" and a second TV activity use."""
    import copy
    (root / "logos").mkdir()
    (root / "logos" / "own.png").write_bytes(PNG)
    (root / "logos" / "both.png").write_bytes(PNG + b"\0" * 300)
    project = projects.project_for(remote)
    project["assets"] = [{"source": "logos/own.png", "name": "own.png"},
                         {"source": "logos/both.png", "name": "both.png"}]
    watch = project["activities"][0]
    watch["image_buttons"] = [["BBC One", "channel", 101, "own.png"],
                              ["News", "channel", 231, "both.png"]]
    news = copy.deepcopy(watch)
    news.update(id="news", label="Watch the news",
                image_buttons=[["News", "channel", 231, "both.png"]])
    project["activities"].append(news)
    return project, watch, news


def test_a_900_activity_s_logos_are_in_its_size_and_a_shared_one_is_shared(tmp_path):
    project, watch, movie = _with_logos("harmony-900", tmp_path)
    split = _breakdown(project, tmp_path)
    for measure in ("zip", "unpacked"):
        rows = {p.key: p for p in split[measure].parts if p.key}
        own = rows[("activity", str(watch["id"]))]
        assert own.pictures > 0
        assert any("own.png" in c.note and c.pictures == c.size for c in own.children)
        assert any(c.name == "BBC One logo" for c in own.children)
        assert not any("both.png" in c.note for c in own.children)
        shared = next(p for p in split[measure].parts if p.kind == space_detail.SHARED)
        (item,) = [c for c in shared.children if c.name == "News logo"]
        assert set(item.users) == {f'Activity "{watch["label"]}"',
                                   f'Activity "{movie["label"]}"'}
        # each user is told what it also uses, without adding it to its number
        assert own.also_shared and own.also_shared[0][0] == item.size
        assert own.size == sum(c.size for c in own.children)
    # in the memory count too: the pictures' names, a few units
    memory = {p.key: p for p in split["memory"].parts if p.key}
    assert 0 < memory[("activity", str(watch["id"]))].pictures < 50


def test_the_650_s_backgrounds_that_depend_on_the_count_have_their_own_row(tmp_path):
    project = projects.project_for("harmony-650")
    parts = _breakdown(project, tmp_path)["image"].parts
    (row,) = [p for p in parts if p.name.startswith("Page backgrounds")]
    assert row.kind == space_detail.OTHER and row.children
    assert all(c.name.startswith("Background of") for c in row.children)
    fixed = next(p for p in parts if p.kind == space_detail.FIXED)
    assert not any(c.name.startswith("Background of") for c in fixed.walk())


def test_a_breakdown_that_does_not_add_up_is_not_shown(tmp_path, monkeypatch):
    from afterglow.backends.harmony_pk import accounting
    real = accounting.split

    def short(payload, project, model="900"):
        out = real(payload, project, model)
        out["memory"][0].size -= 1
        return out
    monkeypatch.setattr(accounting, "split", short)
    with pytest.raises(space_detail.NotSplit):
        _breakdown(projects.project_for("harmony-900"), tmp_path)


@pytest.mark.parametrize("remote", ["harmony-650", "harmony-900"])
def test_a_name_with_quotes_and_markup_characters_is_kept_as_it_is(remote, tmp_path):
    """The row is named from the project's own text: an apostrophe, a quote, an
    ampersand or an angle bracket comes through the build unchanged."""
    label = 'Tom & <Jerry> "d\'eclairage"'
    project = projects.project_for(remote)
    project["devices"][0]["label"] = label
    split = _breakdown(project, tmp_path)
    for b in split.values():
        names = {p.name for p in b.parts if p.kind == space_detail.DEVICE}
        assert f'Device "{label}"' in names


def test_a_project_past_the_true_limit_is_still_split(tmp_path, monkeypatch):
    """Past the true limit is when the owner most needs to see what to remove: the
    breakdown's build is measured, not refused (nothing it builds is ever written)."""
    from dataclasses import replace
    project = projects.project_for("harmony-650")
    small = replace(remotes.get("harmony-650"), space={"measures": [
        {"id": "image", "true": 600_000, "safe": 580_000}]})
    monkeypatch.setattr(remotes, "for_project", lambda _project: small)
    b = _breakdown(project, tmp_path)["image"]
    assert b.used > b.true
    assert sum(p.size for p in b.parts) == b.used
    assert not [p for p in b.parts if p.kind == space_detail.FREE]
    from afterglow.gui.space_detail import heading
    said = heading(b, "Harmony 650")
    assert "past the remote's limit" in said and "cannot be written" in said


@pytest.mark.parametrize("remote", ["harmony-650", "harmony-700"])
def test_following_a_650_build_does_not_change_one_byte_of_it(remote, tmp_path,
                                                             monkeypatch):
    """The accounting follows the composer through one build (compose.OBSERVE); the
    image it follows must be the image built without it, byte for byte."""
    import copy

    from afterglow import ezhex
    from afterglow.backends.harmony_650 import accounting, compose
    fixed = compose.build_stamp()
    monkeypatch.setattr(compose, "build_stamp", lambda now=None: fixed)
    project = projects.project_for(remote)
    profile = remotes.get(remote)

    def build(variant, name):
        variant = copy.deepcopy(variant)
        variant["settings"]["out_file"] = str(tmp_path / name)
        with contextlib.redirect_stdout(io.StringIO()):
            return ConfigBuildService(tmp_path, record=False).build_result(variant).artifact

    plain = ezhex.read(build(project, "plain.ezhex").read_bytes()).payload
    artifact, tops = accounting.space_breakdown(
        project, profile, lambda variant: build(variant, "followed.ezhex"))
    followed = ezhex.read(artifact.read_bytes()).payload
    assert followed == plain
    assert sum(p.size for p in tops["image"]) == len(plain)
    assert compose.OBSERVE.get() is None           # nothing left following later builds


@pytest.mark.parametrize("remote", ["harmony-900", "harmony-1100", "harmony-650"])
def test_fixed_is_what_every_configuration_carries_not_what_grows_with_devices(
        remote, tmp_path):
    """On the 1100 its command sequences (ActionList elements in UserConfiguration.xml)
    were put under Fixed: 129% of the safe count on a big project. What is Fixed stays
    the same when devices are added; what a device adds is its own."""
    import copy
    project = projects.project_for(remote)
    for i, activity in enumerate(project["activities"]):
        activity.setdefault("id", f"act{i}")
    more = copy.deepcopy(project)
    for n in range(3):
        extra = copy.deepcopy(project["devices"][0])
        extra["id"] = f"{extra['id']}x{n}"
        extra["label"] = f"{extra.get('label', 'Device')} {n}"
        more["devices"].append(extra)

    def fixed(p):
        return {m: sum(x.size for x in b.parts if x.kind == space_detail.FIXED)
                for m, b in _breakdown(p, tmp_path).items()}
    before, after = fixed(project), fixed(more)
    for measure in before:
        # a little may move (a list's own entries), never a device's worth
        assert after[measure] - before[measure] <= max(16, before[measure] // 20), measure


def test_a_device_s_extras_are_never_given_to_an_activity_with_its_number():
    """The 1100's ActionList names and the Off activity's steps name a device by its id;
    an activity numbered the same must not be taken for it."""
    import xml.etree.ElementTree as ET

    from afterglow.backends.harmony_pk import accounting
    root = ET.fromstring(
        "<Config><Device><Id>7</Id></Device><Activity><Id>7</Id></Activity>"
        "<Activity><Id>-1</Id><Power><Off>7</Off></Power></Activity>"
        '<ActionList name="7_Power_Press"><Action/></ActionList></Config>')
    device, activity = root[0], root[1]
    owners = {device: (("device", "d"), "Device"), activity: (("activity", "a"), "Activity")}
    extras = accounting._extras(root, owners)
    assert set(extras) == {device} and len(extras[device]) == 2


@pytest.mark.parametrize("remote, reused", [("harmony-900", True), ("harmony-1100", True),
                                            ("harmony-650", False)])
def test_the_bar_s_build_is_split_without_building_again(remote, reused, tmp_path,
                                                          monkeypatch):
    """A 222-device 900 took 87 s more in the window after the bar had measured it. The
    900's and 1100's breakdown splits the finished file, so the bar's build is used; the
    650's follows its build as it runs, so it builds."""
    import copy

    from afterglow import build_service
    project = projects.project_for(remote)
    for i, activity in enumerate(project["activities"]):
        activity.setdefault("id", f"act{i}")
    variant = copy.deepcopy(welcome.most(project))
    variant["settings"]["out_file"] = str(tmp_path / "bar.ezhex")
    with contextlib.redirect_stdout(io.StringIO()):
        built = ConfigBuildService(tmp_path, record=False).build_result(variant).artifact
    plain = _breakdown(project, tmp_path)
    builds = []
    real = build_service.ConfigBuildService.build_result
    monkeypatch.setattr(build_service.ConfigBuildService, "build_result",
                        lambda self, p: builds.append(1) or real(self, p))
    with contextlib.redirect_stdout(io.StringIO()):
        shared = {b.measure: b for b in space_detail.breakdown(project, tmp_path, built)}
    assert (builds == []) is reused
    assert {m: [(p.name, p.size) for p in b.parts] for m, b in shared.items()} == \
        {m: [(p.name, p.size) for p in b.parts] for m, b in plain.items()}
