"""The window of what takes the space (gui/space_detail.py): the list and the picture show
the same parts and follow each other."""
from __future__ import annotations

import pytest

from afterglow import space_detail as sd
from afterglow.qt.QtCore import QRectF


def _breakdown(used=60_000, safe=100_000):
    tv = sd.Part('Device "TV"', 30_000, sd.DEVICE, key=("device", "tv"), children=[
        sd.Part("Commands", 20_000), sd.Part("Pages", 10_000)])
    amp = sd.Part('Device "Amp"', 10_000, sd.DEVICE, key=("device", "amp"), children=[
        sd.Part("Commands", 10_000)])
    watch = sd.Part('Activity "Watch TV"', 8_000, sd.ACTIVITY, key=("activity", "w"),
                    children=[sd.Part("Help", 5_000), sd.Part("Screen buttons", 3_000)],
                    pictures=3_000)
    music = sd.Part('Activity "Music"', 2_000, sd.ACTIVITY, key=("activity", "m"))
    shared = sd.Part("Shared by several (counted once)", 4_000, sd.SHARED, children=[
        sd.Part("Letters used in several names", 4_000,
                users=('Activity "Music"', 'Activity "Watch TV"'))])
    fixed = sd.Part("Fixed: every configuration carries it", used - 54_000, sd.FIXED)
    parts = [tv, amp, watch, music, fixed, shared]
    if used < safe:
        parts.append(sd.Part("Free, up to the safe size", safe - used, sd.FREE))
    return sd.Breakdown("image", used, safe, safe + 5_000, parts)


@pytest.fixture
def view(qapp_or_skip):
    from afterglow.gui.space_detail import MeasureView
    widget = MeasureView(_breakdown(), "Harmony 650")
    widget.resize(1000, 600)
    widget.show()
    qapp_or_skip.processEvents()
    yield widget
    widget.close()


def _part(view, name):
    return next(p for top in view.breakdown.parts for p in top.walk() if p.name == name)


def _centre(view, part):
    rect = view.picture.cell_of(part)
    assert rect is not None, part.name
    return rect.center()


def test_the_picture_shows_only_what_the_owner_made_and_shared(view):
    shown = {p.kind for p in view.picture.parts}
    assert shown == {sd.DEVICE, sd.ACTIVITY, sd.SHARED}
    assert "Not shown in the picture: 6.0 KB every configuration carries." == \
        view.left_out.text()
    # the list has every row, so it adds up to the bar
    assert view.list.topLevelItemCount() == len(view.breakdown.parts)


def test_selecting_a_row_outlines_its_cell(view):
    amp = _part(view, 'Device "Amp"')
    view.list.setCurrentItem(view.list.item_of(amp))
    assert view.picture.selected is amp
    from afterglow.gui.space_detail import PART_ROLE
    commands = view.list.item_of(amp).child(0)
    view.list.setCurrentItem(commands)
    assert view.picture.selected is commands.data(0, PART_ROLE)
    assert view.picture.cell_of(view.picture.selected) is not None


def test_hovering_a_cell_marks_its_row_and_opens_nothing(view):
    """Hover only highlights: the pointer crossing the picture left rows open that the
    user never touched. A part inside a closed row marks that row; an open one, itself."""
    tv = _part(view, 'Device "TV"')
    pages = _part(view, "Pages")
    view.picture.hovered.emit(pages)
    assert view.list.delegate.hover is tv
    assert not view.list.item_of(pages).parent().isExpanded()
    view.list.item_of(tv).setExpanded(True)
    view.picture.hovered.emit(pages)
    assert view.list.delegate.hover is pages


def test_clicking_a_cell_opens_its_owner_in_both_and_back_closes_it(view):
    tv = _part(view, 'Device "TV"')
    pages = _part(view, "Pages")
    view.picture.clicked.emit(pages)
    assert view.path == [tv]
    assert [p.name for p in view.picture.parts] == ["Commands", "Pages"]
    assert view.list.item_of(tv).isExpanded()
    assert view.list.currentItem() is view.list.item_of(pages)
    assert view.crumb.text() == 'All > Device "TV"'
    view.back.click()
    assert view.path == [] and view.crumb.text() == "All"
    assert not view.back.isEnabled()


def test_a_double_click_opens_the_owner_s_editor_from_any_of_its_parts(view):
    opened = []
    view.open_owner.connect(opened.append)
    view.picture.activated.emit(_part(view, "Help"))
    view.list.itemActivated.emit(view.list.item_of(_part(view, 'Device "Amp"')), 0)
    view.picture.activated.emit(_part(view, "Letters used in several names"))
    assert opened == [("activity", "w"), ("device", "amp")]


def test_a_click_inside_an_owner_opens_the_owner_not_the_part(view):
    watch = _part(view, 'Activity "Watch TV"')
    help_part = _part(view, "Help")
    view.picture.clicked.emit(help_part)
    assert view.path == [watch]
    assert view.list.currentItem() is view.list.item_of(help_part)


def test_a_real_click_in_the_picture_reaches_the_cell_under_it(view, qapp_or_skip):
    from afterglow.qt.QtCore import Qt
    from afterglow.qt.QtTest import QTest
    help_part = _part(view, "Help")
    point = _centre(view, help_part)
    QTest.mouseClick(view.picture, Qt.MouseButton.LeftButton,
                     pos=point.toPoint())
    assert view.path == [_part(view, 'Activity "Watch TV"')]


def test_over_the_safe_size_the_largest_owners_are_flagged(qapp_or_skip):
    from afterglow.gui.space_detail import FLAG, MeasureView, flagged
    b = _breakdown(used=120_000, safe=100_000)
    marked = {p.name for p in b.parts if id(p) in flagged(b)}
    assert marked == {'Device "TV"', 'Device "Amp"', 'Activity "Watch TV"'}
    view = MeasureView(b, "Harmony 650")
    texts = {view.list.topLevelItem(i).text(0): view.list.topLevelItem(i).text(3)
             for i in range(view.list.topLevelItemCount())}
    assert texts['Device "TV"'] == FLAG and texts["Fixed: every configuration carries it"] \
        == "" and texts["Shared by several (counted once)"] == ""
    assert "over by 20 KB" in view.heading.text()


def test_a_small_window_keeps_the_list_and_hides_the_picture(view, qapp_or_skip):
    from afterglow.gui.space_detail import PICTURE_MIN_WIDTH
    view.resize(PICTURE_MIN_WIDTH - 100, 400)
    qapp_or_skip.processEvents()
    assert not view.picture.isVisible() and view.list.isVisible()
    view.resize(PICTURE_MIN_WIDTH + 200, 400)
    qapp_or_skip.processEvents()
    assert view.picture.isVisible()


def test_the_tooltip_says_how_much_is_pictures_and_what_is_shared():
    from afterglow.gui.space_detail import tooltip
    b = _breakdown()
    watch = next(p for p in b.parts if p.name == 'Activity "Watch TV"')
    watch.also_shared = [(4_000, ('Activity "Music"',))]
    text = tooltip(watch, b)
    assert tooltip(watch.children[0], b, watch).startswith('Help - Activity "Watch TV"')
    assert "Pictures: 3.0 KB of it." in text
    assert 'Also uses 4.0 KB shared with Activity "Music", counted in Shared' in text
    assert text.isascii()


def test_squarified_cells_fill_the_area_in_proportion():
    from afterglow.gui.space_detail import squarify
    sizes = [50, 25, 12, 8, 5]
    rects = squarify(sizes, QRectF(0, 0, 400, 300))
    areas = [r.width() * r.height() for r in rects]
    for size, area in zip(sizes, areas):
        assert area == pytest.approx(400 * 300 * size / 100, rel=1e-6)
    bounds = QRectF(0, 0, 400, 300).adjusted(-1e-6, -1e-6, 1e-6, 1e-6)
    assert all(bounds.contains(r) for r in rects)


def test_the_bar_opens_the_window_and_the_marker_its_popup(qapp_or_skip):
    from afterglow.gui.status_bar import ProjectStatusBar
    bar = ProjectStatusBar()
    got = []
    bar.space_clicked.connect(lambda: got.append("space"))
    bar.limits_clicked.connect(lambda: got.append("limits"))
    bar.space.clicked.emit()
    bar.limits.clicked.emit()
    assert got == ["space", "limits"]


def test_a_double_clicked_owner_opens_in_its_editor_in_the_main_window():
    from types import SimpleNamespace

    from afterglow.gui.app import MainWindow
    edited = []
    window = SimpleNamespace(
        project={"devices": [{"id": "tv"}, {"id": "amp"}], "activities": [{"id": "w"}]},
        devices_tab=SimpleNamespace(edit_device=lambda i: edited.append(("device", i))),
        activities_tab=SimpleNamespace(edit_activity=lambda i: edited.append(("act", i))),
        tabs=SimpleNamespace(setCurrentWidget=lambda w: None),
        raise_=lambda: None, activateWindow=lambda: None)
    MainWindow._open_owner(window, ("device", "amp"))
    MainWindow._open_owner(window, ("activity", "w"))
    MainWindow._open_owner(window, ("device", "gone"))
    assert edited == [("device", 1), ("act", 0)]


def test_a_count_over_its_safe_limit_is_said_as_the_bar_says_it():
    from afterglow import space
    from afterglow.gui.space_detail import heading
    b = sd.Breakdown("memory", 77_527, 76_000, 80_000, [], counted=True)
    reading = space.Reading("memory", 77_527, 76_000, 80_000)
    assert space.bar_text(reading) == "Over by 3%"
    assert heading(b, "Harmony 900") == ("Memory the Harmony 900 needs to load it: 103% "
                                         "of what it is known to handle - over by 3%")


def test_a_count_past_its_true_limit_is_said_in_one_base():
    """ "over by 943%" beside "remove at least 938%" read as a mismatch: past the true
    limit a count gives the limit itself, in the same % of the safe count."""
    from afterglow.gui.space_detail import heading
    b = sd.Breakdown("memory", 792_680, 76_000, 80_000, [], counted=True)
    said = heading(b, "Harmony 900")
    assert "over by 943%" in said and "remove at least" not in said
    assert "past the remote's limit, about 105% of the same count" in said
    b = sd.Breakdown("image", 2_000_000, 1_700_000, 1_760_000, [])
    said = heading(b, "Harmony 650")
    assert "limit of 1.76 MB" in said and "remove at least 240 KB to make it fit" in said


def test_the_1100_s_count_is_said_with_its_unit_and_no_limit_past_the_safe_one():
    from afterglow.gui.space_detail import heading
    b = sd.Breakdown("memory", 44_000, 40_000, None, [], counted=True,
                     unit="entries in its configuration file")
    said = heading(b, "Harmony 1100")
    assert said == ("Memory the Harmony 1100 needs to load it: 110% of what it is known to "
                    "handle - over by 10%\n44,000 of 40,000 entries in its configuration "
                    "file")
    big = sd.Breakdown("memory", 144_918, 40_000, None, [], counted=True,
                       unit="entries in its configuration file")
    assert all(len(line) <= 100 for line in heading(big, "Harmony 1100").splitlines())


NAMES = ['Device "Console d\'eclairage"', 'Device "Tom & <b>Jerry</b>"']


def test_names_with_quotes_ampersands_and_angle_brackets_show_as_they_are(qapp_or_skip):
    """A name is never read as markup: not in a row, a label, the breadcrumb or a
    tooltip, where Qt would otherwise guess rich text from "<b>"."""
    from afterglow.gui.space_detail import MeasureView
    odd = [sd.Part(name, 5_000, sd.DEVICE, key=("device", str(i)),
                   children=[sd.Part("Commands & codes <1>", 5_000)])
           for i, name in enumerate(NAMES)]
    b = sd.Breakdown("image", 10_000, 100_000, 105_000,
                     odd + [sd.Part("Free, up to the safe size", 90_000, sd.FREE)])
    view = MeasureView(b, 'Harmony "650" & <i>co</i>')
    rows = [view.list.topLevelItem(i) for i in range(2)]
    assert [r.text(0) for r in rows] == NAMES
    for row, name in zip(rows, NAMES):
        tip = row.toolTip(0)
        assert tip.startswith("<qt>")                 # rich text, every name escaped
        from html import escape
        assert escape(name, quote=False) in tip and name not in tip.replace(
            escape(name, quote=False), "")
    view.open_part(odd[1])
    assert view.crumb.text() == f"All > {NAMES[1]}"
    from afterglow.qt.QtCore import Qt
    for label in (view.crumb, view.heading, view.left_out):
        assert label.textFormat() == Qt.TextFormat.PlainText
    assert '"650" & <i>co</i>' in view.heading.text()


def test_each_bar_is_compared_with_the_largest_beside_it(view):
    """The bars compare parts with each other; the size column keeps the number and the
    header the relation to the safe size."""
    lst = view.list
    tv, amp = _part(view, 'Device "TV"'), _part(view, 'Device "Amp"')
    fixed = _part(view, "Fixed: every configuration carries it")
    free = _part(view, "Free, up to the safe size")
    assert lst.compared(tv) == 1.0 and lst.compared(amp) == pytest.approx(1 / 3)
    assert lst.compared(fixed) == pytest.approx(6_000 / 30_000)
    assert lst.compared(free) == 1.0                  # 40 KB on the 30 KB scale: capped
    commands, pages = tv.children
    assert lst.compared(commands) == 1.0 and lst.compared(pages) == 0.5
    assert lst.headerItem().text(2) == "Compared"
    assert lst.item_of(tv).text(1) == "30 KB"


def _palette(highlight, window, base, text, mid):
    from afterglow.qt.QtGui import QColor, QPalette
    pal = QPalette()
    R = QPalette.ColorRole
    for role, c in ((R.Highlight, highlight), (R.Window, window), (R.Base, base),
                    (R.Text, text), (R.WindowText, text), (R.Mid, mid)):
        pal.setColor(QPalette.ColorGroup.Active, role, QColor(c))
        pal.setColor(QPalette.ColorGroup.Inactive, role, QColor(c))
    return pal


PALETTES = {   # each platform's default highlight, light and dark
    "macos-light": ("#0a82ff", "#ececec", "#ffffff", "#000000", "#c8c8c8"),
    "macos-dark": ("#0a84ff", "#323232", "#1e1e1e", "#ffffff", "#505050"),
    "windows-light": ("#0078d7", "#f0f0f0", "#ffffff", "#000000", "#a0a0a0"),
    "windows11-dark": ("#4cc2ff", "#202020", "#2b2b2b", "#ffffff", "#505050"),
    "fusion-light": ("#308cc6", "#efefef", "#ffffff", "#000000", "#b8b8b8"),
    "fusion-dark": ("#2a82da", "#353535", "#2a2a2a", "#ffffff", "#505050"),
    "breeze-light": ("#3daee9", "#eff0f1", "#fcfcfc", "#232627", "#a0a2a3"),
}


@pytest.mark.parametrize("name", sorted(PALETTES))
def test_block_colours_are_not_neon_and_their_names_read(qapp_or_skip, name):
    """A native accent at full saturation (macOS) turned the activity and shared colours
    neon; every block, at every depth, carries its name at 4.5:1 or better."""
    from afterglow.gui.space_detail import SATURATION, colours, contrast, shade, text_on
    pal = _palette(*PALETTES[name])
    found = colours(pal)
    for kind in (sd.DEVICE, sd.ACTIVITY, sd.SHARED):
        assert found[kind].hslSaturation() <= SATURATION
    for kind in (sd.DEVICE, sd.ACTIVITY, sd.SHARED, sd.FIXED, sd.OTHER, sd.FREE):
        for depth in range(4):
            fill = shade(found[kind], pal, depth) if depth else found[kind]
            assert contrast(text_on(fill), fill) >= 4.5, (kind, depth, fill.name())


def test_the_tabs_are_built_as_the_main_window_s(qapp_or_skip, monkeypatch):
    import sys

    from afterglow.gui import space_detail as gsd
    from afterglow.qt.QtCore import Qt
    for platform, document in (("darwin", False), ("linux", True), ("win32", True)):
        monkeypatch.setattr(sys, "platform", platform)
        monkeypatch.setattr(gsd.DetailDialog, "measure", lambda self, project, numbers=None: None)
        dialog = gsd.DetailDialog(None, {}, None, "Harmony 900")
        assert dialog.tabs.documentMode() is document
        assert dialog.tabs.tabBar().focusPolicy() == Qt.FocusPolicy.NoFocus
        dialog.deleteLater()


def test_the_mark_column_shows_only_when_something_is_marked(qapp_or_skip):
    """Under the safe size nothing is marked "largest - remove first", and the empty
    column after Compared is not shown."""
    from afterglow.gui.space_detail import MeasureView
    under = MeasureView(_breakdown(), "Harmony 650")
    assert under.list.isColumnHidden(3)
    over = MeasureView(_breakdown(used=110_000, safe=100_000), "Harmony 650")
    assert not over.list.isColumnHidden(3)


@pytest.mark.parametrize("used, safe", [(715_000, 1_720_000), (48_000, 60_000),
                                         (12_500_000, 33_280_000)])
def test_the_heading_writes_the_number_as_the_bar_does(used, safe):
    from afterglow import space
    from afterglow.gui.space_detail import heading
    shown = space.bar_text(space.Reading("image", used, safe, safe + 1))
    b = sd.Breakdown("image", used, safe, safe + 1, [])
    assert f": {shown} known to be safe" in heading(b, "Harmony 650")


def test_a_long_heading_wraps_and_never_holds_the_window_wide(qapp_or_skip):
    """The oversized 900's heading is a long sentence; it wraps, so the window can still
    be made as narrow as its list and picture allow."""
    from afterglow.gui.space_detail import MeasureView
    b = sd.Breakdown("memory", 792_680, 76_000, 80_000,
                     [sd.Part('Device "x"', 792_680, sd.DEVICE, key=("device", "1"))],
                     counted=True)
    view = MeasureView(b, "Harmony 900")
    assert view.heading.wordWrap()
    assert view.fontMetrics().horizontalAdvance(view.heading.text()) > 600
    assert view.minimumSizeHint().width() < 600
    view.resize(520, 400)
    view.show()
    qapp_or_skip.processEvents()
    assert view.width() < 600 and view.heading.height() > view.fontMetrics().height() * 1.5
    view.close()


def test_the_splitter_shows_a_grip_drawn_from_the_palette(view):
    """Windows' style draws a splitter handle as plain background: the handle paints the
    rows' grip dots itself, in drag_rows.grip_colour."""
    from afterglow.gui.drag_rows import grip_colour
    from afterglow.gui.space_detail import _Handle
    handle = view.splitter.handle(1)
    assert isinstance(handle, _Handle) and handle.width() >= 8
    image = handle.grab().toImage()
    want = grip_colour(handle.palette())
    background = handle.palette().color(handle.backgroundRole())
    # antialiased dots: the darkest pixel is well off the background, toward the grip
    darkest = min((image.pixelColor(x, y) for x in range(image.width())
                   for y in range(image.height())), key=lambda c: c.lightness())
    assert abs(darkest.lightness() - background.lightness()) > 40
    assert abs(darkest.lightness() - want.lightness()) < \
        abs(background.lightness() - want.lightness())


def test_with_the_mark_column_hidden_the_names_take_its_room(qapp_or_skip):
    """Long names were cut while the empty mark column beside Compared kept its width:
    with it hidden (49dafcb) the name column stretches into the room."""
    from afterglow.gui.space_detail import MeasureView
    view = MeasureView(_breakdown(), "Harmony 650")
    view.resize(1000, 600)
    view.show()
    qapp_or_skip.processEvents()
    header = view.list.header()
    assert view.list.isColumnHidden(3)
    used = sum(header.sectionSize(c) for c in range(3))
    assert used >= view.list.viewport().width() - 2       # no empty strip at the end
    view.close()


def test_the_line_under_the_heading_takes_no_room_when_it_has_nothing_to_say(qapp_or_skip):
    from afterglow.gui.space_detail import MeasureView
    b = sd.Breakdown("memory", 10, 100, None, [
        sd.Part('Device "x"', 10, sd.DEVICE, key=("device", "1")),
        sd.Part("Free, up to the safe size", 90, sd.FREE)], counted=True)
    view = MeasureView(b, "Harmony 1100")
    assert view.left_out.text() == "" and view.left_out.isHidden()
    assert not MeasureView(_breakdown(), "Harmony 650").left_out.isHidden()


def test_an_owner_s_header_on_windows_10_reads_black_on_its_green(qapp_or_skip, view):
    """Windows 10's accent (#0078d7) turns activities (44,172,57). A header's name is drawn
    with text_on of the header's own fill, which is black there (7.1:1; white would be
    3.0:1). The white seen on those headers in a shot was the cells' borders."""
    from afterglow.gui.space_detail import colours, contrast, text_on
    from afterglow.qt.QtGui import QColor
    pal = _palette(*PALETTES["windows-light"])
    green = colours(pal)[sd.ACTIVITY]
    assert green.getRgb()[:3] == (44, 172, 57)
    assert text_on(green) == QColor("black") and contrast(text_on(green), green) > 7
    # and the header is what the treemap paints with that rule: a header's pixels
    # include the chosen text colour, never white text on the green
    from afterglow.qt.QtWidgets import QApplication
    QApplication.setPalette(pal)
    try:
        view.picture.update()
        image = view.picture.grab().toImage()
        cell = next(rect for rect, part, depth in view.picture.cells
                    if depth == 0 and part.kind == sd.ACTIVITY)
        header = image.copy(int(cell.x()) + 2, int(cell.y()) + 2,
                            int(cell.width()) - 4, view.picture.HEADER - 4)
        seen = {header.pixelColor(x, y).name() for x in range(header.width())
                for y in range(header.height())}
        assert "#000000" in seen and "#ffffff" not in seen
    finally:
        QApplication.setPalette(QApplication.style().standardPalette())


def test_the_free_row_of_a_nearly_empty_measure_is_not_the_whole_limit():
    from afterglow import space_detail as sd
    from afterglow.gui.space_detail import amount
    files = sd.Breakdown("zip", 13_000, 12_000_000, None, [])
    assert amount(files, 12_000_000 - 13_000) == "11,987 KB"
    count = sd.Breakdown("memory", 10, 36_000, None, [], counted=True)
    assert amount(count, 36_000 - 10) == "99.9%"
