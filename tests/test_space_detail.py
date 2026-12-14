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
