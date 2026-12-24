"""Small reusable Qt presentation helpers."""
from ..i18n import tr
from ..qt.QtCore import QEvent, QObject, Qt
from ..qt.QtWidgets import (QComboBox, QCompleter, QFormLayout, QFrame, QLabel,
                             QProxyStyle, QStyle,
                             QListView)


class _WholeWrappedLabels(QObject):
    """Give every word-wrapped label the height its text needs at the width it got.

    A layout asks a wrapped label for its height before it knows the final width, and
    some styles (KDE's Breeze in a QFormLayout) never ask again: the label is then laid
    out narrower than it was measured, and its last lines are cut off - the help text
    under a property, half a line of a hint. Pinning the minimum height to the height
    for the actual width whenever a label is resized makes the layout make room.

    The height is measured with that pin taken off: a label's heightForWidth counts its
    own minimum height, so a pin set while the label was narrow (two lines) was read
    back as the need at its full width too, and it never came down - a blank line under
    a one-line heading in "What takes the space".
    """

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and isinstance(watched, QLabel) \
                and watched.wordWrap():
            pinned = watched.minimumHeight()
            if pinned:
                watched.setMinimumHeight(0)
            needed = watched.heightForWidth(watched.width())
            if needed > 0:
                watched.setMinimumHeight(needed)
            elif pinned:
                watched.setMinimumHeight(pinned)
        return False


def keep_wrapped_labels_whole(app) -> None:
    """Install the wrapped-label fix for every window `app` opens. Call once."""
    global _installed
    if _installed is None:
        _installed = _WholeWrappedLabels()
        app.installEventFilter(_installed)
        # Taken out before the application starts tearing windows down, so no event
        # reaches the filter while Python and Qt disagree about who still owns it - at
        # quit, and at interpreter exit for a process that never runs the event loop's
        # quit (a test run crashed with a segfault on the way out without this).
        app.aboutToQuit.connect(remove_wrapped_label_fix)
        import atexit
        atexit.register(remove_wrapped_label_fix)


def remove_wrapped_label_fix() -> None:
    """Undo `keep_wrapped_labels_whole`. Safe to call more than once."""
    global _installed
    from ..qt.QtWidgets import QApplication
    app = QApplication.instance()
    if _installed is not None and app is not None:
        app.removeEventFilter(_installed)
    _installed = None


class _FormsGrow(QProxyStyle):
    """The platform's style, except that a form's fields take the width they are given.

    Some styles (KDE's Breeze, macOS) ask forms to keep every field at its size hint, so
    a drop-down of device names in a wide window was drawn a few letters wide - "T'"
    for "TV". A form here is a page of choices, never a dialog laid out to look native.
    """

    def styleHint(self, hint, option=None, widget=None, return_data=None):
        if hint == QStyle.StyleHint.SH_FormLayoutFieldGrowthPolicy:
            grow = QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
            return getattr(grow, "value", grow)       # a Python enum in Qt 6, an int in 5
        return super().styleHint(hint, option, widget, return_data)


def let_form_fields_grow(app) -> None:
    """Install `_FormsGrow` over the application's current style. Call once."""
    if not isinstance(app.style(), _FormsGrow):
        style = app.style()
        # QStyle.name() is Qt 6.1; Qt 5 keeps the same name as the object's name.
        name = style.name() if hasattr(style, "name") else style.objectName()
        app.setStyle(_FormsGrow(name))



class PagesWithoutBox(QProxyStyle):
    """macOS: the window's tabs as a segmented control over the pages, with no box.

    The window's own QTabWidget keeps its tabs out of document mode on macOS, so they
    are the centred segmented control NSTabView and toolbar switchers use. (Document
    mode is the flat strip of Safari's or Terminal's window tabs, which are documents,
    not pages of one window.) What dated it was the rounded box under the control,
    `PE_FrameTabWidget`: current Mac apps put the control straight over the window's
    content. Set on that one QTabWidget only; its tab bar and pages keep the
    application's style.
    """

    def drawPrimitive(self, element, option, painter, widget=None):
        if element == QStyle.PrimitiveElement.PE_FrameTabWidget:
            return
        super().drawPrimitive(element, option, painter, widget)


def pages_without_box() -> PagesWithoutBox:
    """`PagesWithoutBox` over the application's style. Keep a reference: a widget's
    setStyle does not take ownership."""
    from ..qt.QtWidgets import QApplication
    style = QApplication.style()
    base = getattr(style, "baseStyle", lambda: style)() or style   # under _FormsGrow
    name = base.name() if hasattr(base, "name") else base.objectName()
    return PagesWithoutBox(name)

_installed = None


def _live_sheets_class():
    from ..qt.QtWidgets import QWidget

    class LiveSheets(QWidget):
        """Applies the style sheets of the widgets given to `keep_sheet_live` again
        whenever the application's palette changes. A hidden widget without a sheet of
        its own follows the application's palette, so Qt tells it (PaletteChange; or
        ApplicationPaletteChange) with the new palette in. An event filter on the
        application would see every event in the app, and slowed it enough to change
        which of two queued events ran first in a progress dialog test. Holds the widgets
        weakly: a favourites table gives one per row."""

        def __init__(self):
            super().__init__()
            import weakref
            self.widgets = weakref.WeakSet()
            self._pending = False

        def changeEvent(self, event):
            super().changeEvent(event)
            if event.type() in (QEvent.Type.ApplicationPaletteChange,
                                QEvent.Type.PaletteChange) and not self._pending:
                from ..qt.QtCore import QTimer
                self._pending = True
                QTimer.singleShot(0, self._apply)    # once the new palette is in

        def _apply(self):
            self._pending = False
            for widget in list(self.widgets):
                try:
                    sheet = widget.styleSheet()
                    widget.setStyleSheet("")
                    widget.setStyleSheet(sheet)
                except RuntimeError:                 # its C++ side is gone already
                    self.widgets.discard(widget)

    return LiveSheets


_live_sheets = None


def keep_sheet_live(widget) -> None:
    """A widget with a style sheet keeps the palette it had when the sheet was set: when
    the system turns dark or light it, and every widget inside it, keeps the old colours,
    and a `palette(...)` in the sheet stays the old colour (a light card list kept black
    lines and a dark hover after macOS turned light, seen on the test Mac; the widget is
    sent no palette event of its own). The sheet is applied again whenever the
    application's palette changes."""
    global _live_sheets
    from ..qt.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        return
    if _live_sheets is None:
        _live_sheets = _live_sheets_class()()
        app.aboutToQuit.connect(_live_sheets.deleteLater)
    _live_sheets.widgets.add(widget)


def icon_button(icon, tip: str, name: str = "", menu=None, size=None, push=False,
                small=False):
    """A small button with an icon and no text: a row's Edit, its menu, an editor's
    remove. On Windows and Linux a QToolButton, as before. On macOS a
    native push button: there a tool button outside a toolbar is drawn as an old square
    bevelled box beside the rounded push buttons (seen on the test Mac), and an
    auto-raised one is boxed all the same. A push button keeps the rounded native bezel,
    the hit area and the focus ring; its icon follows the palette as before. With
    `menu`, a click opens it under the button (a push button's own menu draws a
    pull-down arrow). `size` is (width, height); on macOS the height is the push
    button's own, so the bezel stays the rounded one. `push`: elsewhere a push button
    of that width, as an editor's remove button already was. `small`: on macOS the
    small native control size, for a button that is part of another (an activity
    row's Sound and Picture pencils, under the row's own)."""
    import sys
    from ..qt.QtCore import QSize
    from ..qt.QtWidgets import QPushButton, QToolButton
    if sys.platform == "darwin":
        button = QPushButton(icon, "")
        button.setIconSize(QSize(14, 14) if small else QSize(16, 16))
        if small:
            button.setAttribute(Qt.WidgetAttribute.WA_MacSmallSize)
        if menu is not None:
            button.clicked.connect(lambda _=False: menu.popup(_menu_point(button, menu)))
        if size is not None:
            button.setFixedSize(max(size[0], button.sizeHint().height()),
                                button.sizeHint().height())
    elif push:
        button = QPushButton(icon, "")
        if size is not None:
            button.setFixedWidth(size[0])
    else:
        button = QToolButton()
        button.setIcon(icon)
        if menu is not None:
            button.setMenu(menu)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            button.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        if size is not None:
            button.setFixedSize(*size)
    button.setToolTip(tip)
    if name:
        button.setAccessibleName(name)
    return button


def _menu_point(button, menu):
    """Where a button's menu opens: under it, or above it where the screen has no room
    below - as a tool button's own menu does. Left to Qt, a menu near the bottom of
    the screen was pushed up over the button that opened it (seen on the test Mac)."""
    from ..qt.QtCore import QPoint
    below = button.mapToGlobal(QPoint(0, button.height()))
    screen = button.screen()
    if screen is None:
        return below
    height = menu.sizeHint().height()
    if below.y() + height > screen.availableGeometry().bottom() + 1:
        above = button.mapToGlobal(QPoint(0, 0)).y() - height
        if above >= screen.availableGeometry().top():
            return QPoint(below.x(), above)
    return below


def separator() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFrameShadow(QFrame.Shadow.Sunken)
    return line


def bold_label(text: str, size: int | None = None) -> QLabel:
    label = QLabel(text)
    font = label.font()
    font.setBold(True)
    if size:
        font.setPointSize(size)
    label.setFont(font)
    return label


def whole_text(field, most: int = 360) -> None:
    """Make a small dialog's field wide enough for what it shows - a combo's entries, a
    line's grey hint - in any language, up to `most`."""
    line = field.lineEdit() if isinstance(field, QComboBox) else field
    texts = [line.placeholderText()] if line is not None else []
    if isinstance(field, QComboBox):
        texts += [field.itemText(at) for at in range(field.count())]
    wide = max((field.fontMetrics().horizontalAdvance(text) for text in texts), default=0)
    beside = 44 if isinstance(field, QComboBox) else 16         # its frame, and the arrow
    field.setMinimumWidth(min(wide + beside, most))


class FilterCombo(QComboBox):
    """A combo box that can be typed into to narrow a long list.

    Qt's default popup grows with the number of entries, so a device with seventy
    commands opens a list taller than the screen: the top and bottom run off it and the
    entry you want may not be reachable. That is not a cosmetic problem - it is how
    `CBL/SAT` got recorded as `DSPSimulation`.

    So: the popup is bounded and scrolls, and typing filters. Selection is still by
    `currentData()`, exactly as a plain combo.
    """

    def __init__(self, parent=None, visible_items: int = 12):
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setMaxVisibleItems(visible_items)
        # A styled view is what makes setMaxVisibleItems actually bound the popup;
        # the native one ignores it on most platforms.
        self.setView(QListView())
        self.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)

        completer = QCompleter(self.model(), self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.setCompleter(completer)
        self.lineEdit().setPlaceholderText(tr("type to filter..."))

    def set_items(self, items):
        """`items` is [(text, data)] or [(text, data, icon)]."""
        self.clear()
        for entry in items:
            if len(entry) == 3:
                text, data, icon = entry
                self.addItem(icon, text, data)
            else:
                text, data = entry
                self.addItem(text, data)
        self.setCurrentIndex(0 if self.count() else -1)

    def select_data(self, value) -> bool:
        index = self.findData(value)
        if index >= 0:
            self.setCurrentIndex(index)
            return True
        return False


def order_by_participation(devices, participating):
    """Devices in this activity first, everything else after a separator.

    Ordering rather than filtering, deliberately. A macro may legitimately poke a
    device the activity does not otherwise use - closing the blinds when a film starts
    is exactly that - and hiding it would make a real setup impossible to express. But
    the ones the activity is built around should not have to be hunted for.

    Returns `(ordered_devices, index_to_put_a_separator_at)`.
    """
    if not participating:
        return list(devices), None
    wanted = set(participating)
    taking_part = [d for d in devices if d["id"] in wanted]
    others = [d for d in devices if d["id"] not in wanted]
    if not taking_part or not others:
        return taking_part + others, None
    return taking_part + others, len(taking_part)
