"""The 1100's activity screens as pictures, and their middles as whole sheets
(activity_screens, screen_picture, favourites_sheet)."""
import copy

import pytest


def _device(ident, names, label=None):
    return {"id": ident, "label": label or ident, "model": "",
            "commands": [[name, name, "00", "00", None] for name in names]}


TV = _device("2", ["Play", "Pause", "Guide", "Info", "Select", "1", "2"], "TV")
FAVOURITES = [[f"Channel {n}", "channel", str(100 + n), None] for n in range(1, 9)] + [
    ["Recordings", "command", ["2", "Guide"], None]]
WATCH = {"id": "9", "label": "Watch TV", "type": "VirtualGeneric", "control": "2",
         "display": "2", "image_buttons": FAVOURITES,
         "screen_groups": [
             ["Favorites", [{"slot": "SideBarLeft1", "label": "Guide", "icon": "list",
                             "device": "2", "command": "Guide"},
                            {"slot": "SideBarRight1", "label": "Info", "device": "2",
                             "command": "Info"}]],
             ["Misc", [{"label": "Pick", "device": "2", "command": "Select", "position": 0},
                       {"label": "One", "device": "2", "command": "1", "position": 2}]]],
         "properties": {"ControlGroup_Favorites": "True", "ControlGroup_Misc": "True",
                        "ControlGroup_Numbers": "True"}}


@pytest.fixture
def page(qapp_or_skip):
    from afterglow import remotes
    from afterglow.gui.activity_screens import ActivityTabsPage
    made = ActivityTabsPage([TV], copy.deepcopy(WATCH), remote=remotes.get("harmony-1100"))
    made.resize(900, 560)
    made.show()
    yield made
    from afterglow.qt.QtWidgets import QApplication
    made.hide()
    made.deleteLater()
    QApplication.processEvents()


def _corner(page, group):
    return page._tab_of[group]["corner"]


def test_a_side_bar_place_gives_its_icon_and_its_text_apart(page):
    """The remote draws an icon or a text; both are kept apart, never one over the
    other - the picture puts the text small under the icon (screen_sheet.paint_face)."""
    assert page.face("Favorites", "SideBarLeft1") == ("Guide", "", "list", False)
    assert page.face("Favorites", "SideBarRight1") == ("Info", "", None, False)
    assert page.face("Favorites", "SideBarLeft2") == ("Left 2", "", None, True)


def test_a_place_is_named_as_people_read_it_in_its_menu_and_its_tip(page):
    assert page._place_name("Favorites", "SideBarRight1") == "Right 1"
    assert page.tip("Favorites", "SideBarRight1").startswith("Right 1: TV: Info")
    assert page._place_name("Discs", "DiscNext") == "Next Disc"


def test_a_place_with_text_under_an_icon_draws_the_text_below_the_icon(qapp_or_skip):
    """Rendered: the rows the text takes are under the icon's rows, not among them."""
    from afterglow.qt.QtCore import QRectF, Qt
    from afterglow.qt.QtGui import QFont, QImage, QPainter, QPixmap
    from afterglow.gui.screen_sheet import colours, paint_face
    from afterglow.qt.QtWidgets import QApplication
    icon = QPixmap(32, 32)
    icon.fill(Qt.GlobalColor.transparent)
    painter_icon = QPainter(icon)
    painter_icon.fillRect(0, 0, 32, 32, QApplication.palette().text())
    painter_icon.end()
    image = QImage(80, 80, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    font = QFont()
    paint_face(painter, QRectF(0, 0, 80, 80), ("Recordings", "", icon),
               colours(QApplication.palette()), font, font, icon_caption=True)
    painter.end()
    rows = [y for y in range(80) if any(image.pixelColor(x, y).alpha() for x in range(80))]
    icon_rows = [y for y in rows if image.pixelColor(40, y).alpha() == 255]
    assert icon_rows and max(rows) > max(icon_rows) + 2, "text below the icon"


def test_a_drag_from_one_side_bar_place_to_another_swaps_them_and_shows_both(page):
    from afterglow.qt.QtCore import QEvent, QPointF, Qt
    from afterglow.qt.QtGui import QMouseEvent
    from afterglow.qt.QtWidgets import QApplication
    corner = _corner(page, "Favorites")
    page.tabs.setCurrentIndex(page._index_of(corner))
    QApplication.processEvents()
    picture = page._pictures[corner]
    start = picture.side_rect("SideBarLeft1").center()
    end = picture.side_rect("SideBarRight3").center()

    def send(kind, point, button, buttons):
        event = QMouseEvent(kind, QPointF(point), QPointF(picture.mapToGlobal(QPointF(point).toPoint())),
                            button, buttons, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(picture, event)

    left = Qt.MouseButton.LeftButton
    send(QEvent.Type.MouseButtonPress, start, left, left)
    send(QEvent.Type.MouseMove, start + QPointF(20, 0), Qt.MouseButton.NoButton, left)
    assert picture.drag is not None
    send(QEvent.Type.MouseMove, end, Qt.MouseButton.NoButton, left)
    assert picture.drag["target"] == "SideBarRight3"
    send(QEvent.Type.MouseButtonRelease, end, left, Qt.MouseButton.NoButton)
    assert picture.drag is None
    # one widget paints every place: both show what they now hold
    assert picture.face("SideBarLeft1")[3] is True
    assert picture.face("SideBarRight3")[:3] == ("Guide", "", "list")
    spec = {}
    page.apply(spec)
    assert {"slot": "SideBarRight3", "label": "Guide", "icon": "list", "device": "2",
            "command": "Guide"} in dict(spec["screen_groups"])["Favorites"]


def test_the_picture_shows_the_first_page_and_edit_opens_every_page(page):
    corner = _corner(page, "Favorites")
    picture = page._pictures[corner]
    kind, entries, grid, _describe, pages = picture.middle
    assert kind == "page" and grid == (3, 2) and pages == 2 and len(entries) == 9
    assert "your 9 favourites, 2 pages; page 1 is shown" in page._hints[corner].text()
    assert page._edits[corner].text() == "Edit the favourites..."
    # a tile of the first page opens the sheet at it
    picture.middle_clicked.emit(4)
    full = page._fulls["Favorites"]
    assert page._stacks[corner].currentWidget() is full
    assert page._aboves[corner].isHidden()
    assert page.favourites.sheet.current == 4
    assert "<b>Top right: Favourites</b> - 9 on 2 pages" == full.heading.text()
    full._escape()
    assert page._stacks[corner].currentIndex() == 0 and not page._aboves[corner].isHidden()


def test_escape_puts_a_held_tile_back_before_it_leaves_the_sheet(page):
    corner = _corner(page, "Favorites")
    page.open_middle(corner, 0)
    sheet = page.favourites.sheet
    sheet.begin_drag(sheet.entries[0], source=0)
    page._fulls["Favorites"]._escape()
    assert sheet.drag is None
    assert page._stacks[corner].currentWidget() is page._fulls["Favorites"]
    page._fulls["Favorites"]._escape()
    assert page._stacks[corner].currentIndex() == 0


def test_the_corner_s_tab_is_named_after_what_it_shows(page):
    corner = _corner(page, "Favorites")
    index = page._index_of(corner)
    assert page.tabs.tabText(index) == "Top right: Favourites"
    page.show_screen("Discs", True)
    assert page.tabs.tabText(index) == "Top right: Discs"
    page.show_screen("Discs", False)
    assert page.tabs.tabText(index) == "Top right: Nothing"        # as its Shows reads
    assert not page._pictures[corner].isVisibleTo(page)


def test_favourites_are_edited_moved_and_removed_on_the_sheet(page):
    favourites = page.favourites
    sheet = favourites.sheet
    assert favourites.get_buttons() == [tuple(entry) for entry in FAVOURITES]
    sheet.set_current(1)
    favourites.label.setText("Two")
    favourites._label_edited("Two")
    favourites._number_edited("12a")              # not a number: nothing changes yet
    assert favourites.get_buttons()[1][2] == "102"
    favourites._number_edited("202")
    assert favourites.get_buttons()[1][:3] == ("Two", "channel", "202")
    favourites._number_edited("x")
    favourites.tunes.setText("x")
    favourites._number_done()
    assert favourites.tunes.text() == "202"
    sheet.moved.emit(1, 7)                         # across to page 2
    assert favourites.get_buttons()[7][0] == "Two" and sheet.current == 7
    assert favourites.said.text() == "Page 2, place 2"
    sheet.set_current(8)
    assert not favourites.does.isHidden() and favourites.tunes.isHidden()
    assert favourites.does.full_text() == "Sends Guide"
    favourites._remove()
    assert len(favourites.get_buttons()) == 8 and sheet.current == 7
    assert sheet.noun == "favourites" and sheet.gaps is False
    assert sheet.in_view is None          # the screen tab's sheet sizes tiles its own way


def test_the_page_of_buttons_is_edited_on_the_sheet_and_kept_by_position(page):
    misc = page._misc
    assert misc.get_buttons() == [
        {"label": "Pick", "device": "2", "command": "Select", "position": 0}, None,
        {"label": "One", "device": "2", "command": "1", "position": 2}]
    misc.sheet.moved.emit(2, 0)
    spec = {}
    page.apply(spec)
    assert [(entry.get("label"), entry.get("position"))
            for entry in dict(spec["screen_groups"])["Misc"]] == [("One", 0), ("Pick", 1)]


def test_nothing_changed_writes_nothing(qapp_or_skip):
    from afterglow import remotes
    from afterglow.gui.activity_wizard import ActivityEditor
    act = copy.deepcopy(WATCH)
    editor = ActivityEditor([TV], existing=act, remote=remotes.get("harmony-1100"))
    page = editor.p3b
    for corner in list(page._stacks):
        page.open_middle(corner)
        page.close_middle(corner)
    spec = editor._collect()
    assert spec["screen_groups"] == act["screen_groups"]
    assert [list(entry) for entry in spec["image_buttons"]] == act["image_buttons"]


def test_the_fixed_places_say_what_they_send_only_when_it_is_another_name(page):
    page.set_slot("Transport", "Play", {"device": "2", "command": "Pause"})
    assert page.face("Transport", "Play") == ("Play", "Pause", None, False)
    page.set_slot("Transport", "Play", {"device": "2", "command": "Play"})
    assert page.face("Transport", "Play") == ("Play", "", None, False)
    assert page.face("Numbers", "NumberStar") == ("*", "", None, True)


def test_the_keyboard_walks_the_places_and_enter_clicks_one(page):
    from afterglow.qt.QtCore import Qt
    from afterglow.qt.QtTest import QTest
    corner = _corner(page, "Transport")
    page.tabs.setCurrentIndex(page._index_of(corner))
    picture = page._pictures[corner]
    clicked = []
    picture.place_clicked.disconnect()
    picture.place_clicked.connect(clicked.append)
    picture.setFocus()
    picture.focus = 0                                    # Left 1
    QTest.keyClick(picture, Qt.Key.Key_Right)
    assert picture.place_names()[picture.focus] != ("slot", "SideBarLeft1")
    QTest.keyClick(picture, Qt.Key.Key_Return)
    assert clicked and not clicked[0].startswith("SideBarLeft")


def test_the_picture_gives_way_to_the_words_under_it(qapp_or_skip):
    """Mac pass 4: at the editor's opening size the line under the Favourites picture
    was cut - in the editor's scroll area the picture took its full proportions as its
    height for the width, and the page scrolled."""
    from afterglow import remotes
    from afterglow.gui.activity_wizard import ActivityEditor
    from afterglow.qt.QtWidgets import QApplication, QScrollArea
    editor = ActivityEditor([TV], existing=copy.deepcopy(WATCH),
                            remote=remotes.get("harmony-1100"))
    editor.show()
    editor.show_section("screen_buttons")
    page = editor.p3b
    corner = _corner(page, "Favorites")
    page.tabs.setCurrentIndex(page._index_of(corner))
    holder = editor.stack.currentWidget()
    assert isinstance(holder, QScrollArea)
    picture, hint = page._pictures[corner], page._hints[corner]
    # as tall as the 1100 asks for and shorter; Qt 5's metrics need ~650 at least
    for height in (760, 700):
        editor.resize(900, height)
        for _ in range(3):
            QApplication.processEvents()
        assert holder.verticalScrollBar().maximum() == 0, height
        bottom = hint.mapTo(holder.viewport(), hint.rect().bottomLeft()).y()
        assert bottom <= holder.viewport().height(), (height, bottom)
        assert picture.height() <= picture.tallest(picture.width())
    editor.close()


def test_the_1100_s_screens_ask_the_editor_for_room(qapp_or_skip):
    from afterglow import remotes
    from afterglow.gui.activity_wizard import ActivityEditor
    from afterglow.gui.sections import _opening_size
    editor = ActivityEditor([TV], existing=copy.deepcopy(WATCH),
                            remote=remotes.get("harmony-1100"))
    asked = [_opening_size(editor.stack.widget(i)) for i in range(editor.stack.count())]
    wanted = [size for size in asked if size is not None]
    assert len(wanted) == 1 and wanted[0] == editor.p3b.opening_size()
    editor.show()
    from afterglow.qt.QtWidgets import QApplication
    QApplication.processEvents()
    room = editor.screen().availableGeometry()
    frame = editor.frameGeometry().size() - editor.size()
    # as big as it asks, where the screen has the room for it
    assert editor.stack.width() >= wanted[0].width() or \
        editor.width() == room.width() - frame.width()
    assert editor.stack.height() >= wanted[0].height() or \
        editor.height() == room.height() - frame.height()
    editor.close()
    # an editor with no such page opens as before
    other = ActivityEditor([TV], existing={"id": "1", "label": "TV", "control": "2"},
                           remote=remotes.get("harmony-900"))
    other.show()
    QApplication.processEvents()
    assert other.width() <= 900 + 1 or other.width() == room.width() - frame.width()
    other.close()


def test_no_sheet_widget_changes_its_own_size_from_a_resize(qapp_or_skip):
    """Qt 5 crashed when the picture set its own maximum height from its resize event,
    re-entering the layout. The picture, the cut label and the favourites' note line
    leave their sizes to the layout (screen_sheet.Column): none has a resize event."""
    from afterglow.gui.favourites_sheet import _Said
    from afterglow.gui.screen_picture import ScreenPicture
    from afterglow.gui.screen_sheet import Elided
    for cls in (ScreenPicture, Elided, _Said):
        assert "resizeEvent" not in vars(cls), cls.__name__


def test_a_column_gives_its_least_and_lets_a_picture_grow_to_its_proportions(
        qapp_or_skip):
    from afterglow.gui.screen_picture import ScreenPicture
    from afterglow.gui.screen_sheet import Column, Quiet
    from afterglow.qt.QtWidgets import QApplication, QWidget
    holder = QWidget()
    column = Column(holder)
    column.setContentsMargins(0, 0, 0, 0)
    picture = ScreenPicture([], lambda slot: ("", "", None, False), lambda slot: "")
    words = Quiet("Click a side-bar place to change it. " * 4)
    words.setWordWrap(True)
    column.add(picture, 1)
    column.add(words)
    # asked for a width, only the least: the picture's minimum and the words' lines
    assert column.heightForWidth(600) == 240 + words.heightForWidth(600) + column._gap()
    for height in (900, 330):
        holder.resize(600, height)
        holder.show()
        QApplication.processEvents()
        assert picture.height() <= picture.tallest(600)
        assert words.geometry().bottom() < height
    assert picture.height() < picture.tallest(600)       # 330 high: it gave way
    holder.close()
