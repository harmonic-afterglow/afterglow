"""The remote's picture in the editors: every key the remote has is drawn, a click on a
key is that key, and no two keys' shapes overlap - for every remote with a drawing.
Shapes are found in the drawing itself (its outlines, a rocker cut into its keys, the
650's screen band left out), so a redrawn art.svg can break any of these."""
from __future__ import annotations

import pytest

from afterglow import remotes

DRAWN = [profile for profile in remotes.load_all() if getattr(profile, "hard_key_art", None)]
# and each model drawn apart from its profile's own, as the 676 beside the 688
DRAWN += [remotes.with_skin_art(profile, skin) for profile in list(DRAWN)
          for skin in sorted((profile.art or {}).get("skins") or {})]


def _id(profile) -> str:
    return profile.id + ("-" + profile.art["svg"].removesuffix(".svg")
                         if profile.art["svg"] != "art.svg" else "")


def _inside(shape, n=12):
    """Points of ``shape``, from a grid over its bounds."""
    from afterglow.qt.QtCore import QPointF
    box = shape.boundingRect()
    points = (QPointF(box.x() + box.width() * (i + .5) / n,
                      box.y() + box.height() * (j + .5) / n)
              for i in range(n) for j in range(n))
    return [point for point in points if shape.contains(point)]


@pytest.fixture(params=DRAWN, ids=_id)
def picture(request, qapp_or_skip):
    from afterglow.gui.keys_view import RemoteKeys
    widget = RemoteKeys(request.param)
    widget.resize(400, 800)
    return request.param, widget


def test_every_key_the_remote_has_is_drawn(picture):
    profile, widget = picture
    art = profile.hard_key_art
    assert widget.has_picture()
    drawn = set(art["keys"]) | set(art.get("unassignable") or {})
    assert set(profile.hard_keys) <= drawn
    assert set(art["keys"]) <= set(widget.keys())


def test_a_click_on_a_key_is_that_key(picture):
    _profile, widget = picture
    to_widget = widget._transform()
    for key, shape in widget._keys.items():
        points = _inside(shape)
        assert points, f"{key} has no shape"
        hits = [widget.key_at(to_widget.map(point)) for point in points]
        # all but the odd point on an edge, or in the sliver a d-pad's parts share
        assert hits.count(key) >= 0.9 * len(hits), f"{key}: {set(hits)}"


def test_no_two_keys_overlap(picture):
    _profile, widget = picture
    names = list(widget._keys)
    for i, first in enumerate(names):
        for second in names[i + 1:]:
            a, b = widget._keys[first], widget._keys[second]
            if not a.boundingRect().intersects(b.boundingRect()):
                continue
            points = _inside(a, 16)
            shared = sum(b.contains(point) for point in points) / len(points)
            assert shared <= 0.05, f"{first} and {second} share {shared:.0%}"


def test_a_remote_without_a_drawing_shows_its_keys_as_a_grid(qapp_or_skip):
    import dataclasses

    from afterglow.gui.keys_view import RemoteKeys
    profile = dataclasses.replace(remotes.get("harmony-900"), art=None)
    widget = RemoteKeys(profile)
    assert not widget.has_picture()
    assert set(widget.keys()) == set(profile.hard_keys)


def test_the_keys_can_be_walked_and_picked_from_the_keyboard(qapp_or_skip):
    from afterglow.qt.QtCore import Qt
    from afterglow.qt.QtTest import QTest

    from afterglow.gui.keys_view import RemoteKeys
    widget = RemoteKeys(remotes.get("harmony-650"))
    widget.resize(300, 600)
    picked = []
    widget.key_clicked.connect(picked.append)
    order = widget.keys()
    QTest.keyClick(widget, Qt.Key.Key_Right)
    QTest.keyClick(widget, Qt.Key.Key_Right)
    QTest.keyClick(widget, Qt.Key.Key_Return)
    assert picked == [order[1]]
    QTest.keyClick(widget, Qt.Key.Key_Left)
    QTest.keyClick(widget, Qt.Key.Key_Space)
    assert picked == [order[1], order[0]]


def test_shapes_are_kept_on_disk_and_read_back_the_same(qapp_or_skip):
    """Working them out takes about a second; the next start reads them instead."""
    from afterglow.qt.QtCore import QRectF

    from afterglow.gui import keys_view
    profile = remotes.get("harmony-650")
    art = profile.hard_key_art
    keys_view._SHAPES.clear()
    first = keys_view.RemoteKeys(profile)
    cache = keys_view._shapes_file(art["svg"], QRectF(*art["view"]), art)
    assert cache.is_file()
    keys_view._SHAPES.clear()
    body, keys, fixed = keys_view._read_shapes(cache)
    again = keys_view.RemoteKeys(profile)
    assert set(again._keys) == set(first._keys)
    for key, shape in again._keys.items():
        assert shape.boundingRect() == first._keys[key].boundingRect()
    cache.write_bytes(b"not shapes")                # a broken file is worked out again
    keys_view._SHAPES.clear()
    assert set(keys_view.RemoteKeys(profile)._keys) == set(first._keys)
    del body, keys, fixed


def test_a_model_drawn_apart_is_shown_for_its_skin_and_only_for_it():
    """A 676 project shows the 676, a 670's the 670; a 688's, or a project naming no
    skin, the profile's own."""
    def drawing(skin):
        project = {"settings": {"remote": "harmony-688", "skin": skin}}
        return remotes.for_project(project).hard_key_art["svg"].name
    assert drawing(12) == "art-676.svg"
    assert drawing(16) == "art-675.svg"
    # and a model's keys are those its drawing has: the 675's colour keys, no Page keys
    keys_of = remotes.for_project({"settings": {"remote": "harmony-688", "skin": 16}}).hard_keys
    assert {"Red", "Green", "Yellow", "Blue"} <= set(keys_of)
    assert not {"PageUp", "PageDown"} & set(keys_of)
    assert "Red" not in remotes.for_project({"settings": {"remote": "harmony-688"}}).hard_keys
    assert drawing(50) == "art-670.svg"
    assert drawing(None) == drawing(10) == "art.svg"


def _faded(widget):
    """The rows where a fade hides the drawing wholly, in the drawing's units: the
    middle fifth across each join, and the first fifth of an end's fade."""
    view = widget._view
    join, reach = view.width() * widget.JOIN, view.width() * widget.FADE * 2.5
    rows = [(y - 0.2 * join, y + 0.2 * join) for y in widget._joins]
    if "top" in widget._cropped:
        rows.append((view.top(), view.top() + 0.2 * reach))
    if "bottom" in widget._cropped:
        rows.append((view.bottom() - 0.2 * reach, view.bottom()))
    return rows


def test_a_fade_where_something_is_left_out_hides_no_key(picture):
    """Where a band is closed up or the view cuts the case off, the drawing fades into
    the background - never over a key."""
    profile, widget = picture
    for top, bottom in _faded(widget):
        for key, shape in widget._keys.items():
            box = shape.boundingRect()
            assert box.bottom() <= top or box.top() >= bottom, (profile.id, key)


@pytest.mark.parametrize("remote, skin", [("harmony-650", None), ("harmony-one", None),
                                          ("harmony-800", None), ("harmony-688", 50)])
def test_the_picture_fades_out_where_part_of_the_remote_is_left_out(remote, skin,
                                                                     qapp_or_skip):
    """The 650's screen band closed up, the One's and the 800's screens cut off,
    the 670's screen left out of its drawing: across each, a row of the background."""
    from afterglow.gui.keys_view import RemoteKeys
    widget = RemoteKeys(remotes.with_skin_art(remotes.get(remote), skin))
    widget.resize(400, 800)
    rows = _faded(widget)
    assert rows
    image = widget.grab().toImage()
    ground = widget.palette().window().color().name()
    transform = widget._transform()
    left = round(transform.map(widget._view.topLeft()).x()) + 1
    right = round(transform.map(widget._view.topRight()).x()) - 1
    for top, bottom in rows:
        y = round(transform.m22() * (top + bottom) / 2 + transform.dy())
        assert {image.pixelColor(x, y).name() for x in range(left, right, 3)} == {ground}
