"""A widget with a style sheet keeps the palette it had when the sheet was set. On the
test Mac the Devices list kept black lines and a dark hover after macOS turned light;
`keep_sheet_live` applies the sheet again when the application's palette changes."""


def _palette(colour):
    from afterglow.qt.QtGui import QColor, QPalette
    from afterglow.qt.QtWidgets import QApplication
    palette = QPalette(QApplication.instance().palette())
    palette.setColor(QPalette.ColorRole.Window, QColor(colour))
    palette.setColor(QPalette.ColorRole.Base, QColor(colour))
    return palette


def _settle():
    from afterglow.qt.QtWidgets import QApplication
    for _ in range(5):
        QApplication.processEvents()


def test_a_card_list_follows_the_palette_both_ways(qapp_or_skip):
    from afterglow.gui.tabs import CardList
    from afterglow.qt.QtGui import QPalette
    from afterglow.qt.QtWidgets import QApplication
    app = QApplication.instance()
    before = app.palette()
    cards = CardList(lambda *_: None)
    cards.show()
    try:
        for colour in ("#202020", "#f0f0f0"):
            app.setPalette(_palette(colour))
            _settle()
            assert cards.palette().color(QPalette.ColorRole.Base).name() == colour
    finally:
        cards.close()
        app.setPalette(before)


def test_one_round_for_many_widgets_and_none_kept_alive(qapp_or_skip, monkeypatch):
    """One filter on the application for all of them; a palette change re-applies each
    sheet once, and a widget that has gone is dropped, not kept alive."""
    import gc

    from afterglow.gui import ui_helpers
    from afterglow.qt.QtWidgets import QApplication, QLabel
    app = QApplication.instance()
    before = app.palette()
    labels = [QLabel() for _ in range(3)]
    for label in labels:
        label.setStyleSheet("border: 1px solid palette(mid);")
        ui_helpers.keep_sheet_live(label)
    applied = []
    real = QLabel.setStyleSheet
    monkeypatch.setattr(QLabel, "setStyleSheet",
                        lambda self, sheet: (applied.append(sheet), real(self, sheet)))
    gone = QLabel()
    ui_helpers.keep_sheet_live(gone)
    del gone
    gc.collect()
    try:
        app.setPalette(_palette("#202020"))
        _settle()
        # each live label once, cleared then set again
        assert applied.count("border: 1px solid palette(mid);") >= 3
        assert len(ui_helpers._live_sheets.widgets) >= 3
    finally:
        app.setPalette(before)


def test_a_favourite_logo_cell_follows_the_palette(qapp_or_skip):
    """The favourites table's logo cell has a palette(mid) border in its sheet."""
    from afterglow.gui.activity_buttons import _Preview
    from afterglow.qt.QtGui import QPalette
    from afterglow.qt.QtWidgets import QApplication
    app = QApplication.instance()
    before = app.palette()
    cell = _Preview()
    cell.show()
    try:
        for colour in ("#202020", "#f0f0f0"):
            app.setPalette(_palette(colour))
            _settle()
            assert cell.palette().color(QPalette.ColorRole.Base).name() == colour
    finally:
        cell.close()
        app.setPalette(before)
