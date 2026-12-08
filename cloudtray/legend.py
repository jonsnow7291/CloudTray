"""What the badges of the file manager mean."""
import os

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QGridLayout, QLabel, QVBoxLayout

from .i18n import t

BADGES = ("offline", "local", "partial", "cloud", "gdoc", "backup")
EMBLEMS = os.path.join(os.path.dirname(__file__), "assets", "emblems")


def badge_pixmap(name, size=22):
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(os.path.join(EMBLEMS, f"cloudtray-{name}.svg")).render(painter)
    painter.end()
    return pixmap


class LegendDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("legend_title"))
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        grid = QGridLayout()
        for row, name in enumerate(BADGES):
            icon, text = QLabel(), QLabel(t(f"legend_{name}"))
            icon.setPixmap(badge_pixmap(name))
            text.setWordWrap(True)
            grid.addWidget(icon, row, 0)
            grid.addWidget(text, row, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        note = QLabel(t("legend_note"))
        note.setWordWrap(True)
        lay.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(t("close"))
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
