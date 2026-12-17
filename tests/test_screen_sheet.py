"""The screen sheet: every page of a remote's screen at once, and the device Screen page
built on it.

The page was a Commands list, six loose buttons, a table whose two columns said the same
thing and a small preview of one page that did not move the table: the user found it
overwhelming and wasteful, and the list was cut at its bottom edge.
"""
from __future__ import annotations

import pytest

from afterglow.qt.QtCore import QPointF

from afterglow.gui.device_screen import PAGE_ROLE
from afterglow.gui.screen_sheet import fit_lines, grow, pieces


# the room the tiles take
def test_one_page_grows_to_the_largest_tile():
    assert grow(647, 330, (2, 2), 1) == (200, 110, 1)


def test_two_pages_sit_side_by_side_and_fill_the_height():
    """The 900's two pages used to leave half the sheet blank under 96 x 58 tiles."""
    width, height, per_row = grow(445, 392, (2, 3), 2)
    assert per_row == 2 and width == 98 and height > 80


def test_many_pages_go_compact_and_scroll():
    """63 pages are scanned, not admired: short tiles, as many pages to a row as fit,
    and as wide as the row leaves room for."""
    width, height, per_row = grow(445, 392, (2, 2), 63)
    assert per_row == 2 and 96 <= width <= 100 and height == 86
    assert grow(647, 330, (2, 2), 63)[2] == 2
    # the 1100's 3 x 3, one page to a row, uses the row's width
    assert grow(460, 392, (3, 3), 3)[:2] == (144, 86)


def test_favourites_can_ask_for_two_pages_in_view():
    width, height, per_row = grow(650, 372, (2, 3), 3, aspect=0.8, smallest=(94, 74),
                                  largest=(170, 130), visible=2)
    assert per_row == 2 and width > 140 and height > 100


# what a tile says
def test_a_long_name_breaks_at_its_capitals_and_nothing_is_added():
    assert pieces("InputComponent1") == ["Input", "Component1"]     # no lone "1"
    assert pieces("DirectTvRecord") == ["Direct", "Tv", "Record"]


def test_a_long_name_wraps_onto_two_lines_and_is_cut_only_when_it_must(qapp_or_skip):
    from afterglow.qt.QtGui import QFontMetrics
    from afterglow.qt.QtWidgets import QApplication
    metrics = QFontMetrics(QApplication.font())
    width = metrics.horizontalAdvance("Component1") + 2
    assert fit_lines(metrics, "InputComponent1", width, 2) == ["Input", "Component1"]
    cut = fit_lines(metrics, "PictureModeCinemaProfessional", width, 2)
    assert len(cut) == 2 and cut[-1].endswith("..")
    assert fit_lines(metrics, "Mute", width, 2) == ["Mute"]


def test_a_tile_shows_the_command_only_where_it_differs():
    from afterglow.gui.device_screen import describe
    assert describe(["InputHdmi1", "InputHdmi1"]) == ("InputHdmi1", "", None)
    assert describe(["Guide", "TV Guide"]) == ("TV Guide", "Guide", None)
    assert describe(["PowerToggle", "Power Toggle", "powerON"]) == (
        "Power Toggle", "", "powerON")


# the keyboard
@pytest.fixture
def sheet(qapp_or_skip):
    from afterglow.gui.screen_sheet import ScreenSheet
    sheet = ScreenSheet((2, 3))
    sheet.resize(450, 400)
    sheet.set_entries([["C%d" % n, "C%d" % n] for n in range(9)] + [None, ["X", "X"]],
                      current=0)
    return sheet


def test_arrows_walk_the_places_across_pages(sheet):
    from afterglow.qt.QtCore import Qt
    none = Qt.KeyboardModifier.NoModifier
    sheet.key(Qt.Key.Key_Down, none)
    assert sheet.current == 2
    sheet.key(Qt.Key.Key_PageDown, none)
    assert sheet.current == 8 and sheet.place_of(8) == (2, 3)
    sheet.key(Qt.Key.Key_End, none)
    assert sheet.current == 10
    sheet.key(Qt.Key.Key_Home, none)
    assert sheet.current == 0


def test_ctrl_arrows_ask_to_move_the_picked_button(sheet):
    from afterglow.qt.QtCore import Qt
    moves, removes = [], []
    sheet.moved.connect(lambda a, b: moves.append((a, b)))
    sheet.remove_requested.connect(removes.append)
    sheet.key(Qt.Key.Key_Right, Qt.KeyboardModifier.ControlModifier)
    sheet.key(Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier)
    assert moves == [(0, 1)] and removes == [0]


def test_a_screen_reader_hears_the_picked_place(sheet):
    sheet.set_current(9)
    assert sheet.canvas.accessibleName() == "Empty place, page 2, place 4"
    sheet.set_current(10)
    assert sheet.canvas.accessibleName() == "Button X, page 2, place 5"


# the device Screen page
def _rows(*names):
    return [[name, name, "", "", None] for name in names]


def test_the_add_button_fills_a_picked_empty_place(qapp_or_skip):
    """Adding used to land at the end, or after the picked row - never in a gap."""
    from afterglow.gui.device_screen import DeviceScreenPage
    rows = _rows("A", "B", "C", "D")
    page = DeviceScreenPage({"screen_buttons": [["A", "A"], None, ["B", "B"]]},
                            lambda: rows)
    page.sheet.set_current(1)
    assert page.add_btn.text() == "Put in the empty place"
    page.commands.setCurrentRow(3)                   # D
    page._add()
    assert page.entries() == [["A", "A"], ["D", "D"], ["B", "B"]]
    assert page.add_btn.text() == "Add to the screen"
    page.commands.item(2).setSelected(True)          # C, and D still picked
    page.sheet.set_current(0)
    page._add()
    assert [e[0] for e in page.entries()] == ["A", "C", "D", "D", "B"]


def test_the_list_marks_where_each_command_is_and_sorts_as_people_do(qapp_or_skip):
    from afterglow.gui.device_screen import PAGE_ROLE, DeviceScreenPage
    rows = _rows("Command 10", "Command 2", "Menu")
    page = DeviceScreenPage({"screen_buttons": [["Menu", "Menu"]] * 6 + [["Command 2",
                                                                         "Two"]]},
                            lambda: rows)
    names = [page.commands.item(i).text() for i in range(page.commands.count())]
    assert names == ["Command 2", "Command 10", "Menu"]
    assert [page.commands.item(i).data(PAGE_ROLE) for i in range(3)] == [
        "page 2", None, "page 1"]


def test_the_list_folds_away_when_every_command_is_on_the_screen(qapp_or_skip):
    from afterglow.gui.device_screen import DeviceScreenPage
    rows = _rows("A", "B")
    page = DeviceScreenPage({"screen_buttons": [["A", "A"]]}, lambda: rows)
    page.show()
    assert page.side.isVisible() and not page.fold_btn.isVisible()
    page.rest_action.trigger()
    assert not page.side.isVisible() and page.fold_btn.text() == "Show the 2 commands"
    page.fold_btn.click()
    assert page.side.isVisible() and page.fold_btn.text() == "Hide the commands"
    page.close()


def test_the_commands_list_ends_on_a_whole_row(qapp_or_skip):
    from afterglow.gui.device_screen import WholeRows
    from afterglow.qt.QtWidgets import QListWidget
    view = QListWidget()
    view.addItems([str(n) for n in range(50)])
    holder = WholeRows(view)
    holder.show()
    for height in (200, 233, 301):
        holder.resize(196, height)
        inner = view.height() - 2 * view.frameWidth()
        assert inner % holder.row_height() == 0 and view.height() <= height
    holder.close()


def test_moves_by_buttons_and_the_fields_follow_the_pick(qapp_or_skip):
    from afterglow.gui.device_screen import DeviceScreenPage
    rows = _rows("A", "B", "C")
    page = DeviceScreenPage({"screen_buttons": [["A", "A"], ["B", "Bee"], ["C", "C"]]},
                            lambda: rows)
    page.sheet.set_current(1)
    assert page.text.text() == "Bee" and page.sends.currentText() == "B"
    page.later_btn.click()
    assert [e[0] for e in page.entries()] == ["A", "C", "B"] and page.sheet.current == 2
    assert not page.later_btn.isEnabled()
    page.sends.setCurrentIndex(page.sends.findText("A"))
    page._sends_chosen(0)
    assert page.entries()[2] == ["A", "Bee"]
    page._remove()
    assert [e[0] for e in page.entries()] == ["A", "C"]


def test_more_offers_no_every_command():
    """Every command was a third way to replace the page, easy to confuse with Add the
    rest and Clear; the user let it go."""
    import inspect
    from afterglow.gui import device_screen
    assert "Every command" not in inspect.getsource(device_screen)


# dragging
def _drop(sheet, index, right=False):
    """Hold the drag over place `index` (its left or right half) and let go."""
    rect = sheet.canvas.place_rect(index)
    x = rect.right() - 4 if right else rect.left() + 4
    sheet.update_drag(sheet.canvas.mapToGlobal(QPointF(x, rect.center().y()).toPoint()))
    target = sheet.drag["target"]
    sheet.finish_drag()
    return target


@pytest.fixture
def shown(qapp_or_skip):
    from afterglow.gui.screen_sheet import ScreenSheet
    sheet = ScreenSheet((2, 3))
    sheet.resize(450, 420)
    sheet.set_entries([["C%d" % n, "C%d" % n] for n in range(9)] + [None, ["X", "X"]],
                      current=0)
    sheet.show()
    yield sheet
    sheet.close()


def test_a_tile_dragged_to_another_page_is_inserted_there(shown):
    moves, hints = [], []
    shown.moved.connect(lambda a, b: moves.append((a, b)))
    shown.hint.connect(hints.append)
    shown.begin_drag(shown.entries[8], source=8)
    assert _drop(shown, 1) == ("insert", 1)
    assert moves == [(8, 1)]
    assert any("goes on page 1, before C1; C1 and the buttons after it move one place on"
               in hint for hint in hints)
    assert hints[-1] == "" and shown.drag is None


def test_a_tile_dropped_on_an_empty_place_fills_it_and_nothing_moves(shown):
    swaps = []
    shown.exchanged.connect(lambda a, b: swaps.append((a, b)))
    shown.begin_drag(shown.entries[2], source=2)
    assert _drop(shown, 9) == ("fill", 9)
    assert swaps == [(2, 9)]


def test_alt_swaps_and_a_drop_in_place_does_nothing(shown):
    shown.begin_drag(shown.entries[2], source=2)
    centre = shown.canvas.place_rect(5).center()
    assert shown._target(centre, alt=True) == ("swap", 5)
    assert shown._target(shown.canvas.place_rect(2).center(), alt=False) is None
    shown.cancel_drag()


def test_escape_and_a_drop_outside_change_nothing(shown):
    from afterglow.qt.QtCore import QPoint
    events = []
    shown.moved.connect(lambda *a: events.append(a))
    shown.exchanged.connect(lambda *a: events.append(a))
    shown.begin_drag(shown.entries[0], source=0)
    shown.update_drag(shown.mapToGlobal(QPoint(-200, -200)))
    assert shown.drag["target"] is None
    shown.finish_drag()
    shown.begin_drag(shown.entries[0], source=0)
    shown.cancel_drag()
    assert events == [] and shown.drag is None


def test_the_sheet_scrolls_while_a_drag_is_held_at_its_bottom_edge(qapp_or_skip):
    from afterglow.gui.screen_sheet import ScreenSheet
    from afterglow.qt.QtCore import QPoint
    sheet = ScreenSheet((2, 2))
    sheet.resize(300, 260)
    sheet.set_entries([["C%d" % n, "C%d" % n] for n in range(250)])
    sheet.show()
    sheet.begin_drag(sheet.entries[0], source=0)
    viewport = sheet.viewport()
    sheet.update_drag(viewport.mapToGlobal(QPoint(60, viewport.height() - 5)))
    before = sheet.verticalScrollBar().value()
    for _tick in range(5):
        sheet._scroll_tick()
    assert sheet.verticalScrollBar().value() > before
    sheet.cancel_drag()
    sheet.close()


def test_commands_dragged_from_the_list_go_to_the_exact_place(qapp_or_skip):
    from afterglow.gui.device_screen import DeviceScreenPage
    rows = _rows("A", "B", "C", "D")
    page = DeviceScreenPage({"screen_buttons": [["A", "A"], None, ["B", "B"]]},
                            lambda: rows)
    page.commands.setCurrentRow(2)                   # C
    page._dropped_in("fill", 1)
    assert [e and e[0] for e in page.entries()] == ["A", "C", "B"]
    page.commands.setCurrentRow(3)                   # D
    page.commands.item(0).setSelected(True)          # and A
    page._dropped_in("insert", 0)
    assert [e and e[0] for e in page.entries()] == ["A", "D", "A", "C", "B"]


# an activity's page on the sheet
DEVICES = [{"id": "1", "label": "TV", "commands": [["Menu", "Menu", "", "", None],
                                                   ["Guide", "Guide", "", "", None]]},
           {"id": "2", "label": "Box", "commands": [["Record", "Record", "", "", None]]}]


def test_an_activity_page_adds_by_drag_and_button_into_its_empty_place(qapp_or_skip):
    from afterglow import remotes
    from afterglow.gui.activity_sheet import COMMAND_ROLE, ActivityScreenPage
    page = ActivityScreenPage(DEVICES, {"soft_buttons": [None, ["Menu", "1", "Menu"]]},
                              remote=remotes.get("harmony-900"))
    page.set_participating(["1", "2"])
    names = [page.commands.topLevelItem(0).child(i).data(0, COMMAND_ROLE)
             for i in range(2)]
    assert names == [("1", "Guide"), ("1", "Menu")]
    assert page.commands.topLevelItem(0).child(1).data(0, PAGE_ROLE) == "page 1"
    page.sheet.set_current(0)
    assert page.add_btn.text() == "Put in the empty place"
    page.commands.setCurrentItem(page.commands.topLevelItem(1).child(0))   # Record
    page._add()
    assert page.get_buttons() == [{"label": "Record", "device": "2", "command": "Record"},
                                  {"label": "Menu", "device": "1", "command": "Menu"}]
    page.commands.setCurrentItem(page.commands.topLevelItem(0).child(0))   # Guide
    page._dropped_in("insert", 0)
    assert [b["command"] for b in page.get_buttons()] == ["Guide", "Record", "Menu"]
    page._exchanged(0, 2)
    assert [b["command"] for b in page.get_buttons()] == ["Menu", "Record", "Guide"]
    page.sheet.set_current(1)
    page._text_edited("Rec")
    assert page.get_buttons()[1]["label"] == "Rec"
    assert page._describe(page.get_buttons()[1]) == ("Rec", "Record", None)


def test_the_layouts_dialog_draws_its_buttons_on_the_sheet(qapp_or_skip):
    from afterglow.gui.activity_layouts_dialog import LayoutDialog
    from afterglow.gui.activity_sheet import ActivityScreenPage
    activity = {"label": "TV", "power_on_devices": ["1"], "layouts": {}}
    dialog = LayoutDialog(activity, DEVICES, "sound")
    assert isinstance(dialog.buttons, ActivityScreenPage)
    assert dialog.save_cancel is not dialog.buttons
    dialog.close()


# found on the Mac and Windows looks at d8cf0d1
def test_modifier_names_follow_the_platform(monkeypatch):
    from afterglow.gui import screen_sheet
    monkeypatch.setattr(screen_sheet.sys, "platform", "darwin")
    assert (screen_sheet.modifier("alt"), screen_sheet.modifier("ctrl")) == ("Option", "Cmd")
    monkeypatch.setattr(screen_sheet.sys, "platform", "win32")
    assert (screen_sheet.modifier("alt"), screen_sheet.modifier("ctrl")) == ("Alt", "Ctrl")


def test_a_disabled_icon_keeps_its_palette_s_transparency(qapp_or_skip):
    """The Mac's disabled text is black at a quarter strength; as a bare colour name it
    was black, so disabled Move arrows and Remove's bin stayed black."""
    from afterglow.qt.QtCore import QSize
    from afterglow.qt.QtGui import QColor, QGuiApplication, QIcon, QPalette
    from afterglow.gui.symbols import icon
    saved = QGuiApplication.palette()
    palette = QPalette(saved)
    palette.setColor(QPalette.ColorGroup.Active, QPalette.ColorRole.ButtonText,
                     QColor(0, 0, 0))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText,
                     QColor(0, 0, 0, 64))
    QGuiApplication.setPalette(palette)
    try:
        image = icon("delete").pixmap(QSize(32, 32), QIcon.Mode.Disabled).toImage()
        alpha = max(image.pixelColor(x, y).alpha() for x in range(32) for y in range(32))
        assert 0 < alpha < 128
    finally:
        QGuiApplication.setPalette(saved)


def test_every_hint_agrees_with_how_many_are_held(shown):
    shown.begin_drag(["A", "A"], count=3)
    end = shown._hint(("insert", len(shown.entries)))
    before = shown._hint(("insert", 1))
    fill = shown._hint(("fill", 9))
    shown.cancel_drag()
    assert end == "Drop here: the 3 commands go at the end."
    assert before.startswith("Drop here: the 3 commands go on page 1, before C1;")
    assert before.endswith("move 3 places on.")
    assert fill == ("Over an empty place: the first of the 3 commands fills it and the "
                    "other 2 follow it.")


def test_the_held_tile_is_its_own_window_and_goes_with_the_drag(shown):
    from afterglow.qt.QtCore import QPoint
    shown.begin_drag(shown.entries[0], source=0)
    shown.update_drag(shown.mapToGlobal(QPoint(-300, -300)))     # outside the sheet
    assert shown.held.isVisible() and shown.held.isWindow()
    shown.cancel_drag()
    assert not shown.held.isVisible()


def test_the_bar_after_a_row_s_last_tile_stays_on_that_row(shown):
    """On the right half of a row's last tile the landing place is the next row's start;
    the bar is drawn at the end of the row, where the pointer is."""
    shown.begin_drag(shown.entries[0], source=0)
    rect = shown.canvas.place_rect(3)            # the end of page 1's second row
    target = shown._target(QPointF(rect.right() - 4, rect.center().y()), alt=False)
    assert target == ("insert", 4) and shown.drag["after"] is True
    shown.cancel_drag()


def test_enter_in_the_page_s_fields_never_presses_save(qapp_or_skip):
    from afterglow.qt.QtCore import Qt
    from afterglow.qt.QtTest import QTest
    from afterglow.qt.QtWidgets import QDialog, QPushButton, QVBoxLayout
    from afterglow.gui.device_screen import DeviceScreenPage
    rows = _rows("A", "B")
    dialog = QDialog()
    layout = QVBoxLayout(dialog)
    page = DeviceScreenPage({"screen_buttons": [["A", "A"]]}, lambda: rows)
    layout.addWidget(page)
    save = QPushButton("Save")
    save.setDefault(True)
    save.clicked.connect(dialog.accept)
    layout.addWidget(save)
    dialog.show()
    page.sheet.set_current(0)
    page.text.setFocus()
    QTest.keyClicks(page.text, "x")
    QTest.keyClick(page.text, Qt.Key.Key_Return)
    assert dialog.isVisible() and dialog.result() == 0
    assert page.entries() == [["A", "Ax"]]
    dialog.close()


def _settle():
    from afterglow.qt.QtTest import QTest
    for _ in range(3):
        QTest.qWait(5)


def test_a_long_list_says_how_much_of_it_is_in_view(qapp_or_skip):
    from afterglow.gui.device_screen import DeviceScreenPage
    rows = _rows(*[f"C{n}" for n in range(80)])
    page = DeviceScreenPage({"screen_buttons": []}, lambda: rows)
    page.resize(673, 532)
    page.show()
    _settle()                         # the note follows a resize just after it
    assert page.count.isVisible()
    assert page.count.text() == f"{page.rows.rows} of 80 - scroll for more"
    page.find.setText("C7")
    assert not page.count.isVisible()                 # 11 match, all in view
    page.close()


# found on the Windows pass at 725193d
def test_add_the_missing_commands_is_off_when_there_are_none(qapp_or_skip):
    from afterglow.gui.device_screen import DeviceScreenPage
    rows = [["PowerOn", "PowerOn", "", "", None], ["Guide", "Guide", "", "", ["Guide"]]]
    page = DeviceScreenPage({"screen_buttons": [["PowerOn", "On"]]}, lambda: rows)
    assert not page.rest_action.isEnabled()              # Guide is on its key
    assert "Nothing to add" in page.rest_action.toolTip()
    page._clear()
    assert page.rest_action.isEnabled() and page.rest_action.text() == \
        "Add the 1 missing command"


def test_a_drag_from_the_list_leaves_the_pick_alone(qapp_or_skip):
    from afterglow.gui.device_screen import DeviceScreenPage
    rows = _rows("A", "B", "C")
    page = DeviceScreenPage({"screen_buttons": [["A", "A"], ["B", "B"]]}, lambda: rows)
    page.show()
    page.sheet.set_current(-1)
    page.sheet.begin_drag(["C", "C"])
    assert page.sheet.current == -1
    page.sheet.cancel_drag()
    assert page.sheet.current == -1
    page.close()


def test_an_activity_marks_every_page_a_command_is_on(qapp_or_skip):
    from afterglow import remotes
    from afterglow.gui.activity_sheet import ActivityScreenPage
    info = {"label": "Info", "device": "1", "command": "Menu"}
    page = ActivityScreenPage(DEVICES, {"soft_buttons": [info] + [None] * 5 +
                                        [{**info, "label": "More info"}]},
                              remote=remotes.get("harmony-900"))
    menu = page.commands.topLevelItem(0).child(1)
    assert menu.data(0, PAGE_ROLE) == "pages 1, 2"


def test_the_count_reads_the_same_each_time(qapp_or_skip):
    from afterglow.gui.device_screen import DeviceScreenPage
    rows = _rows(*[f"C{n}" for n in range(60)])
    page = DeviceScreenPage({"screen_buttons": []}, lambda: rows)
    page.resize(673, 532)
    page.show()
    _settle()
    first = page.count.text()
    page._count()
    page._filter("")
    assert page.count.text() == first
    page.close()


def test_a_selected_row_s_text_reads_on_what_the_style_drew(qapp_or_skip):
    from afterglow.qt.QtCore import QRect
    from afterglow.qt.QtWidgets import QListWidget, QStyle, QStyleOptionViewItem
    from afterglow.gui.device_screen import _PageMark
    from afterglow.gui.screen_sheet import contrast
    view = QListWidget()
    view.addItem("Guide")
    row = QStyleOptionViewItem()
    row.initFrom(view)
    row.rect = QRect(0, 0, 180, 18)
    row.state |= QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_Enabled
    ink = _PageMark._ink(view.style(), row, view, view.palette())
    assert contrast(ink, view.palette().highlight().color()) >= 3.0


def test_a_fields_label_is_elided_never_on_a_dash(qapp_or_skip):
    from afterglow.gui.screen_sheet import Elided
    label = Elided()
    label.setText("<b>Macro, 1 step</b> - Living Room TV - PowerOff")
    label.resize(10_000, 20)
    assert label.toolTip() == ""
    for width in range(60, 400, 7):
        label.resize(width, 20)
        shown = label.text().replace("<b>", "").replace("</b>", "")
        assert not shown.rstrip("….").rstrip().endswith("-"), shown
        if shown != "Macro, 1 step - Living Room TV - PowerOff":
            assert label.toolTip() == "Macro, 1 step - Living Room TV - PowerOff"


def _opened_through_every_section(dialog):
    """Show `dialog` for real - its show event runs - and bring up each section, as an
    owner clicking down the list would; any exception in a slot fails the test."""
    import sys

    from afterglow.qt.QtWidgets import QApplication
    raised = []
    old_hook = sys.excepthook
    sys.excepthook = lambda *info: raised.append(info[1])
    try:
        dialog.show()
        QApplication.processEvents()
        for name in dialog.section_names():
            dialog.show_section(name)
            QApplication.processEvents()
    finally:
        sys.excepthook = old_hook
        dialog.close()
        dialog.deleteLater()
        QApplication.processEvents()
    assert not raised, raised


# found on develop after 5d73ddc: the layouts dialog's page named `buttons` hid the Save
# and Cancel box the dialog's show event puts last in the Tab order
def test_every_section_dialog_opens_and_shows_each_section(qapp_or_skip):
    from afterglow import remotes
    from afterglow.gui.activity_layouts_dialog import LayoutDialog
    from afterglow.gui.activity_wizard import ActivityEditor
    from afterglow.gui.device_wizard import DeviceEditor
    from afterglow.gui.sections import SectionDialog
    activity = {"label": "TV", "power_on_devices": ["1"], "layouts": {}}
    for kind in ("sound", "picture"):
        _opened_through_every_section(LayoutDialog(activity, DEVICES, kind))
    for remote in ("harmony-900", "harmony-1100", "harmony-650"):
        _opened_through_every_section(ActivityEditor(
            DEVICES, existing={"id": "7", "label": "TV", "control": "1"},
            remote=remotes.get(remote)))
    _opened_through_every_section(DeviceEditor(
        [], existing={"id": "1", "label": "TV", "type": "Television",
                      "commands": DEVICES[0]["commands"]}))
    # every dialog built on the base is one of the three above
    assert {cls.__name__ for cls in SectionDialog.__subclasses__()} <= {
        "LayoutDialog", "ActivityEditor", "DeviceEditor"}


def test_the_bar_after_a_page_s_last_tile_stays_on_that_page(qapp_or_skip):
    """Mac pass 4: over the right half of a full page's last tile the bar was drawn at
    the next page's start - with pages one under another, scrolled out of view."""
    from afterglow.gui.screen_sheet import ScreenSheet
    sheet = ScreenSheet((3, 2))
    sheet.gaps = False
    sheet.resize(420, 300)                       # pages one under another
    sheet.set_entries([["C%d" % n, "C%d" % n] for n in range(14)], current=0)
    sheet.show()
    sheet.begin_drag(sheet.entries[0], source=0)
    last = sheet.canvas.place_rect(5)            # page 1's last place
    assert sheet._target(QPointF(last.right() - 4, last.center().y()), alt=False) == \
        ("insert", 6)
    line = sheet.canvas.landing_line(6, sheet.drag["after"])
    assert sheet.canvas.page_rect(0).contains(line.center())
    assert line.x1() > last.right() and line.dx() == 0
    # on the left half of page 2's first tile it is at that tile, on page 2
    first = sheet.canvas.place_rect(6)
    sheet._target(QPointF(first.left() + 4, first.center().y()), alt=False)
    assert sheet.canvas.page_rect(1).contains(
        sheet.canvas.landing_line(6, sheet.drag["after"]).center())
    sheet.cancel_drag()
    sheet.close()


def test_a_list_s_rows_take_the_width_and_its_bar_lies_between_rows(qapp_or_skip):
    from afterglow.gui.screen_sheet import TILE_MAX, ScreenSheet
    sheet = ScreenSheet((1, 3))
    sheet.scrolls = True
    sheet.resize(700, 300)
    sheet.set_entries([["C%d" % n, "C%d" % n] for n in range(8)], current=0)
    sheet.show()
    row = sheet.canvas.place_rect(2)
    assert row.width() > sheet.viewport().width() * 0.9      # not two-thirds of it
    sheet.begin_drag(sheet.entries[0], source=0)
    # the lower half of a row is after it, whatever the side
    target = sheet._target(QPointF(row.left() + 4, row.bottom() - 4), alt=False)
    assert target == ("insert", 3) and sheet.drag["after"] is True
    line = sheet.canvas.landing_line(3, True)
    assert line.dy() == 0 and line.dx() > row.width()        # across the row
    assert row.bottom() < line.y1() < sheet.canvas.place_rect(3).top()
    # what is held is a tile, not the whole row hung past the dialog
    assert sheet.canvas.held_size()[0] == TILE_MAX[0]
    sheet.cancel_drag()
    sheet.close()


def _double_click_then_drag(view, point, sheet):
    """Press, let go, press again at once - the second comes as a double-click - and
    drag: what the Mac did in pass 4."""
    from afterglow.qt.QtCore import QEvent, QPointF, Qt
    from afterglow.qt.QtGui import QMouseEvent
    from afterglow.qt.QtWidgets import QApplication
    viewport = view.viewport()

    def send(kind, at, buttons):
        at = QPointF(at)
        event = QMouseEvent(kind, at, QPointF(viewport.mapToGlobal(at.toPoint())), Qt.MouseButton.LeftButton,
                            buttons, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(viewport, event)
    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    send(QEvent.Type.MouseButtonPress, point, left)
    send(QEvent.Type.MouseButtonRelease, point, none)
    send(QEvent.Type.MouseButtonDblClick, point, left)
    away = QPointF(point) + QPointF(QApplication.startDragDistance() + 8, 0)
    send(QEvent.Type.MouseMove, away, left)
    held = sheet.drag is not None
    sheet.cancel_drag()
    send(QEvent.Type.MouseButtonRelease, away, none)
    return held


def test_a_double_click_and_a_drag_is_the_sheet_s_own_drag(qapp_or_skip):
    """The second press of a double-click came as its own event kind, and the drag
    after it was Qt's: its picture of the row, no bar, no hint."""
    from afterglow import remotes
    from afterglow.gui.activity_sheet import ActivityScreenPage
    from afterglow.gui.device_screen import DeviceScreenPage
    from afterglow.gui.screen_sheet import OwnDrag
    page = ActivityScreenPage(DEVICES, {"soft_buttons": []},
                              remote=remotes.get("harmony-900"))
    page.set_participating(["1", "2"])
    page.show()
    item = page.commands.topLevelItem(0).child(0)
    point = page.commands.visualItemRect(item).center()
    assert _double_click_then_drag(page.commands, point, page.sheet)
    page.close()
    device = DeviceScreenPage({"screen_buttons": []}, lambda: _rows("A", "B"))
    device.show()
    point = device.commands.visualItemRect(device.commands.item(1)).center()
    assert _double_click_then_drag(device.commands, point, device.sheet)
    device.close()
    # and Qt's own drag never starts from either list
    for commands in (page.commands, device.commands):
        assert isinstance(commands, OwnDrag) and commands.startDrag(None) is None
