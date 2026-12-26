"""The few colours and icons that do not come from the desktop's own style."""

from PyQt6.QtCore import QByteArray, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QApplication

from ..paths import RES_DIR

# name: (on a light background, on a dark one)
COLORS = {
    "good": ("#1d7a3e", "#6fc58c"), "bad": ("#b3261e", "#ee8078"), "note": ("#8a5a00", "#e0b25a"),
    "Lith": ("#87592c", "#cf9f70"), "Meso": ("#5d6370", "#c0c5d0"), "Neo": ("#8a6d00", "#dcc66a"),
    "Axi": ("#8c5b00", "#f0b94a"), "Requiem": ("#a3302c", "#e58a80"), "Omnia": ("#6a45b5", "#b9a0f0"),
    "COMMON": ("#87592c", "#cf9f70"), "UNCOMMON": ("#5d6370", "#c0c5d0"), "RARE": ("#8c5b00", "#f0b94a"),
}


def dark():
    return QApplication.palette().color(QPalette.ColorRole.Base).lightness() < 128


def color(name):
    """A colour by name that can be read on the current background, or None."""
    if name == "muted":
        return QApplication.palette().color(QPalette.ColorRole.PlaceholderText)
    return QColor(COLORS[name][dark()]) if name in COLORS else None


def icon(name):
    """One of Ducat's own line icons, in the text colour of the desktop theme."""
    drawing = (RES_DIR / "icons" / f"{name}.svg").read_text("utf-8")
    result = QIcon()
    # The style of Windows 11 only shades the selected row and keeps the text as it is.
    plain = QApplication.style().objectName() == "windows11"
    on_selection = QPalette.ColorRole.WindowText if plain else QPalette.ColorRole.HighlightedText
    for mode, role in ((QIcon.Mode.Normal, QPalette.ColorRole.WindowText),
                       (QIcon.Mode.Selected, on_selection)):
        ink = QApplication.palette().color(role).name()
        svg = QSvgRenderer(QByteArray(drawing.replace("currentColor", ink).encode()))
        for size in (22, 44):
            picture = QPixmap(QSize(size, size))
            picture.fill(Qt.GlobalColor.transparent)
            painter = QPainter(picture)
            svg.render(painter, QRectF(0, 0, size, size))
            painter.end()
            result.addPixmap(picture, mode)
    return result
