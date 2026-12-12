"""Small reusable Qt presentation helpers."""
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
    """

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and isinstance(watched, QLabel) \
                and watched.wordWrap():
            needed = watched.heightForWidth(watched.width())
            if needed > 0 and watched.minimumHeight() != needed:
                watched.setMinimumHeight(needed)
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
        self.lineEdit().setPlaceholderText("type to filter…")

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
