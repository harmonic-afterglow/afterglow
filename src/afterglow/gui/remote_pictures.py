"""The owner's own pictures for the whole remote, on Remote Settings: the background behind
every screen and the slideshow, where the remote has them (the Harmony 1000).

A picture is brought to the remote's size when it is chosen, filling it, and kept in the
logos folder, as a favourite's logo is (activity_buttons.save_logo): the build layer has no
Pillow and the remote scales nothing. The project keeps the picture's name there.
"""
from pathlib import Path

from ..i18n import later, tr, translated
from ..qt.QtCore import QSize, Qt, pyqtSignal
from ..qt.QtGui import QIcon, QPixmap
from ..qt.QtWidgets import (QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                            QMessageBox, QPushButton, QVBoxLayout, QWidget,
                            QSpinBox)

from .activity_buttons import _find_image as find_logo, save_logo

SHOWN = QSize(96, 72)
NAME_WIDTH = 240                 # a longer file name is cut in its middle
FILES = later("Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)")


def fill(src_path, size):
    """The picture at ``src_path`` filling ``size``, what stands over cut off evenly."""
    from PIL import Image, ImageOps

    with Image.open(src_path) as image:
        image = ImageOps.exif_transpose(image).convert("RGBA")
    if image.size != tuple(size):
        image = ImageOps.fit(image, tuple(size), Image.LANCZOS)
    # nothing is behind it on the remote
    canvas = Image.new("RGBA", image.size, (0, 0, 0, 255))
    canvas.alpha_composite(image)
    return canvas


def choose(parent, title: str, size, several: bool = False) -> list[str]:
    """The names of pictures the user picked, prepared for the remote; one that is not a
    picture is said and left out."""
    from .. import paths
    folder = str(paths.logos_dir())
    if several:
        chosen, _filter = QFileDialog.getOpenFileNames(parent, title, folder, translated(FILES))
    else:
        one, _filter = QFileDialog.getOpenFileName(parent, title, folder, translated(FILES))
        chosen = [one] if one else []
    names = []
    for path in chosen:
        try:
            names.append(save_logo(fill(path, size), path).name)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(parent, title, tr("{name} could not be used as a picture.",
                                                  name=Path(path).name) + f"\n\n{exc}")
    return names


def _pixmap(name) -> QPixmap | None:
    found = find_logo(name)
    picture = QPixmap(str(found)) if found else QPixmap()
    return None if picture.isNull() else picture


class BackgroundPicture(QWidget):
    """The picture behind every screen: one of the owner's, else the theme's, else the
    remote's own - as a build chooses."""
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.size_ = (320, 240)
        self.name = self.theme = None
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.shown = QLabel()
        self.shown.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.shown)
        self.said = QLabel()
        row.addWidget(self.said)
        self.choose_btn = QPushButton(tr("Choose..."))
        self.choose_btn.setToolTip(tr("Put a picture of your own behind every screen"))
        self.choose_btn.clicked.connect(self._choose)
        row.addWidget(self.choose_btn)
        self.reset_btn = QPushButton()
        self.reset_btn.clicked.connect(lambda: self._set(None))
        row.addWidget(self.reset_btn)
        row.addStretch(1)
        self.show_name(None)

    def show_name(self, name) -> None:
        self.name = name or None
        self._tell()

    def show_theme(self, picture) -> None:
        """Take the file of the theme's own background, None for a theme without one."""
        self.theme = picture
        self._tell()

    def _tell(self) -> None:
        picture = _pixmap(self.name) if self.name else QPixmap(str(self.theme or ""))
        picture = None if picture is None or picture.isNull() else picture
        self.shown.setPixmap(QPixmap() if picture is None else picture.scaled(
            SHOWN, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation))
        self.shown.setVisible(picture is not None)
        if self.name:
            text = self.name if picture is not None else tr("{name} (missing)", name=self.name)
        else:
            text = tr("The theme's picture") if self.theme else tr("The remote's own")
        self.said.setText(self.said.fontMetrics().elidedText(
            text, Qt.TextElideMode.ElideMiddle, NAME_WIDTH))
        self.said.setToolTip(self.name or "")
        self.reset_btn.setText(tr("Use the theme's") if self.theme else tr("Use the remote's own"))
        self.reset_btn.setVisible(bool(self.name))

    def _set(self, name) -> None:
        self.show_name(name)
        self.changed.emit()

    def _choose(self) -> None:
        names = choose(self, tr("Background picture"), self.size_)
        if names:
            self._set(names[0])


class SlideshowPictures(QWidget):
    """The slideshow's pictures in order; with none the remote shows the theme's, else its
    own."""
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.size_, self.most = (320, 240), 8
        self.standing = "remote"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.said = QLabel()
        self.said.setWordWrap(True)
        layout.addWidget(self.said)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.ViewMode.IconMode)
        self.list.setIconSize(SHOWN)
        self.list.setGridSize(QSize(SHOWN.width() + 12, SHOWN.height() + 28))
        self.list.setFlow(QListWidget.Flow.LeftToRight)
        self.list.setWrapping(True)
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.list.setMinimumHeight(SHOWN.height() + 44)
        self.list.itemSelectionChanged.connect(self._tell)
        layout.addWidget(self.list)
        row = QHBoxLayout()
        self.add_btn = QPushButton(tr("Add pictures..."))
        self.add_btn.clicked.connect(self._add)
        self.earlier_btn = QPushButton(tr("Earlier"))
        self.earlier_btn.clicked.connect(lambda: self._move(-1))
        self.later_btn = QPushButton(tr("Later"))
        self.later_btn.clicked.connect(lambda: self._move(1))
        self.remove_btn = QPushButton(tr("Remove"))
        self.remove_btn.clicked.connect(self._remove)
        for button in (self.add_btn, self.earlier_btn, self.later_btn, self.remove_btn):
            row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        self.list.setMovement(QListWidget.Movement.Static)     # Earlier and Later move it
        # how long each shows, the owner's or the remote's own, where it can be set
        self.speed = QWidget()
        speed = QHBoxLayout(self.speed)
        speed.setContentsMargins(0, 0, 0, 0)
        speed.addWidget(QLabel(tr("Show each picture for:")))
        self.spin = QSpinBox()
        self.spin.setSuffix(" s")
        self.spin.valueChanged.connect(lambda _n: self.changed.emit())
        speed.addWidget(self.spin)
        speed.addStretch(1)
        layout.addWidget(self.speed)
        self.offer_seconds(None)
        self._tell()

    def offer_seconds(self, offered: tuple[int, int, int] | None) -> None:
        """How long a picture may show, as (least, most, default); None hides it."""
        self.speed.setVisible(offered is not None)
        self.default = offered[2] if offered else None
        if offered:
            self.spin.blockSignals(True)         # the range moves the number: no one chose it
            self.spin.setRange(*offered[:2])
            self.spin.blockSignals(False)
            self.show_seconds(None)

    def show_seconds(self, seconds) -> None:
        if self.default is not None:
            self.spin.blockSignals(True)
            self.spin.setValue(int(seconds or self.default))
            self.spin.blockSignals(False)

    def seconds(self) -> int | None:
        """What was chosen, or None: the remote's own."""
        return self.spin.value() if self.spin.value() != self.default \
            and self.default is not None else None

    def show_theme(self, slides) -> None:
        """Take the theme's own slides, None for each of the remote's it leaves."""
        own = [slide is not None for slide in slides]
        self.standing = "remote" if not any(own) else "theme" if all(own) else "both"
        self._tell()

    def names(self) -> list[str]:
        return [self.list.item(at).data(Qt.ItemDataRole.UserRole)
                for at in range(self.list.count())]

    def show_names(self, names, select: int = -1) -> None:
        self.list.clear()
        for name in names or []:
            picture = _pixmap(name)
            item = QListWidgetItem(Path(str(name)).stem if picture is not None
                                   else tr("{name} (missing)", name=name))
            item.setIcon(QIcon(picture) if picture is not None else QIcon())
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setToolTip(str(name))
            self.list.addItem(item)
        if 0 <= select < self.list.count():
            self.list.setCurrentRow(select)
        self._tell()

    def _tell(self) -> None:
        count = self.list.count()
        self.list.setVisible(bool(count))
        self.said.setText(
            tr("{count} of at most {most} pictures.", count=count, most=self.most) + " "
            + {"remote": tr("Remove them all to show the remote's own."),
               "theme": tr("Remove them all to show the theme's."),
               "both": tr("Remove them all to show the theme's and the remote's own."),
               }[self.standing]
            if count else
            {"remote": tr("The remote's own pictures."), "theme": tr("The theme's pictures."),
             "both": tr("The theme's and the remote's own pictures.")}[self.standing] + " "
            + tr("Add up to {most} of yours to show them instead.", most=self.most))
        at = self.list.currentRow() if self.list.selectedItems() else -1
        self.add_btn.setEnabled(count < self.most)
        self.earlier_btn.setEnabled(at > 0)
        self.later_btn.setEnabled(0 <= at < count - 1)
        self.remove_btn.setEnabled(at >= 0)
        for button in (self.earlier_btn, self.later_btn, self.remove_btn):
            button.setVisible(bool(count))

    def _add(self) -> None:
        names = choose(self, tr("Slideshow pictures"), self.size_, several=True)
        room = self.most - self.list.count()
        if len(names) > room:
            QMessageBox.information(
                self, tr("Slideshow pictures"),
                tr("The slideshow holds {most} pictures: the first {room} of the {count} you chose "
                   "were added.", most=self.most, room=room, count=len(names)))
        if names[:room]:
            self.show_names(self.names() + names[:room], self.list.count())
            self.changed.emit()

    def _move(self, by: int) -> None:
        names, at = self.names(), self.list.currentRow()
        names.insert(at + by, names.pop(at))
        self.show_names(names, at + by)
        self.changed.emit()

    def _remove(self) -> None:
        names, at = self.names(), self.list.currentRow()
        names.pop(at)
        self.show_names(names, min(at, len(names) - 1))
        self.changed.emit()
