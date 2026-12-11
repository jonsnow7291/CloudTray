"""Shared pieces of the panels: cards, status pill, rows, collapsible sections and buttons.

Colors come from the user's palette (`palette(...)` in the style sheets), so they follow the desktop theme."""
import hashlib
import json
import os
from pathlib import Path

from PyQt6.QtCore import pyqtSignal, QRect, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QAbstractScrollArea, QFrame, QHBoxLayout, QLabel, QProgressBar, QScrollArea, QToolButton, QVBoxLayout,
    QWidget,
)

from . import config, theme


ASSETS = Path(__file__).parent / "assets"


def asset_icon(name):
    p = ASSETS / name
    return QIcon(str(p)) if p.exists() else QIcon.fromTheme("folder-cloud")


def badge(name, size=30):
    """A small rounded badge with the drive's initial; neutral, no third-party logos."""
    hue = int(hashlib.md5(name.encode()).hexdigest()[:4], 16) % 360
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor.fromHsv(hue, 150, 210))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(0, 0, size, size, size * 0.25, size * 0.25)
    p.setPen(QColor("white"))
    f = QFont()
    f.setBold(True)
    f.setPixelSize(int(size * 0.55))
    p.setFont(f)
    p.drawText(QRect(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, name[:1].upper())
    p.end()
    return pm


BUTTONS = {
    "primary": ("QPushButton { background: palette(highlight); color: palette(highlighted-text); border: none; "
                "border-radius: 8px; padding: 8px 16px; font-weight: 600; } "
                "QPushButton:disabled { background: palette(mid); }"),
    "secondary": ("QPushButton { background: palette(base); color: palette(window-text); border: 1px solid palette(mid); "
                  "border-radius: 8px; padding: 8px 14px; } QPushButton:hover { background: palette(midlight); } "
                  "QPushButton:disabled { color: palette(mid); }"),
    "link": ("QPushButton { background: transparent; color: palette(placeholder-text); border: none; padding: 4px 6px; } "
             "QPushButton:hover { color: palette(window-text); } QPushButton:disabled { color: palette(mid); }"),
}


def styled(button, kind="secondary"):
    """Give a button one of the looks above (or "danger": a link in red)."""
    if kind == "danger":
        button.setStyleSheet(f"QPushButton {{ background: transparent; color: {theme.danger()}; border: none; "
                             "padding: 4px 6px; } QPushButton:hover { text-decoration: underline; }")
    else:
        button.setStyleSheet(BUTTONS[kind])
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def dim(text):
    lab = QLabel(text)
    lab.setStyleSheet("color: palette(placeholder-text)")
    return lab


def progress_bar():
    """Thin bar that shows something is going on (no known end)."""
    bar = QProgressBar()
    bar.setRange(0, 0)
    bar.setTextVisible(False)
    bar.setFixedHeight(6)
    bar.setStyleSheet(THIN_BAR)
    bar.hide()
    return bar


THIN_BAR = ("QProgressBar { background: palette(midlight); border: none; border-radius: 3px; } "
            "QProgressBar::chunk { background: palette(highlight); border-radius: 3px; }")


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()


class Card(QFrame):
    """A rounded box on the base color of the theme."""

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        self.setStyleSheet("QFrame#card { background: palette(base); border: 1px solid palette(mid); "
                           "border-radius: 12px; }")


class Pill(QLabel):
    """Status of a drive as a small rounded label: green when it works, the accent while busy, red on trouble."""

    def __init__(self):
        super().__init__("")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def show_state(self, text, kind):
        color = {"ok": theme.ok(), "error": theme.danger(), "paused": theme.muted()}.get(kind, theme.accent())
        self.setText(text)
        self.setStyleSheet(f"QLabel {{ background: {theme.rgba(color, 0.16)}; color: {color}; border-radius: 11px; "
                           "padding: 3px 10px; font-weight: 600; }")


def status_label():
    return Pill()


class StatTile(Card):
    """A figure with its label and, when it has a limit, a thin bar showing how much of it is used."""

    def __init__(self, label):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(2)
        lay.addWidget(dim(label))
        self.value = QLabel("…")
        self.value.setStyleSheet("font-weight: 600")
        self.value.setWordWrap(True)
        self.value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.value)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setStyleSheet(THIN_BAR)
        self.bar.hide()
        lay.addWidget(self.bar)

    def set(self, text, fraction=None):
        self.value.setText(text)
        self.bar.setVisible(fraction is not None)
        if fraction is not None:
            self.bar.setValue(max(5, int(min(1.0, max(0.0, fraction)) * 1000)) if fraction > 0 else 0)


def title_row(d, status, subtitle=""):
    """Badge, name (with a line under it) and the status pill on the right."""
    row = QHBoxLayout()
    row.setSpacing(12)
    logo = QLabel()
    logo.setPixmap(badge(d.name, 44))
    row.addWidget(logo)
    names = QVBoxLayout()
    names.setSpacing(0)
    names.addWidget(QLabel(f"<b style='font-size:15pt'>{d.name}</b>"))
    if subtitle:
        names.addWidget(dim(subtitle))
    row.addLayout(names, 1)
    row.addWidget(status, 0, Qt.AlignmentFlag.AlignVCenter)
    return row


class ElidedLabel(QLabel):
    """A label that shortens its text with "…" in the middle instead of widening the window."""

    def __init__(self, text=""):
        super().__init__()
        self.full = ""
        self.setMinimumWidth(20)
        self.setText(text)

    def setText(self, text):
        self.full = text
        self.setToolTip(text)
        self._fit()

    def _fit(self):
        super().setText(self.fontMetrics().elidedText(self.full, Qt.TextElideMode.ElideMiddle, max(20, self.width())))

    def resizeEvent(self, event):
        self._fit()
        super().resizeEvent(event)

    def minimumSizeHint(self):
        return QSize(20, super().minimumSizeHint().height())


class Row(QWidget):
    """One line of a list: an optional round icon, a title with a line under it, and a figure on the right."""

    def __init__(self, title, sub="", right="", glyph="", tint=None):
        super().__init__()
        self.title = title
        self.setObjectName("row")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("QWidget#row { border-top: 1px solid palette(midlight); }")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)
        if glyph:
            icon = QLabel(glyph)
            icon.setFixedSize(28, 28)
            icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            color = tint or theme.accent()
            icon.setStyleSheet(f"background: {theme.rgba(color, 0.16)}; color: {color}; border-radius: 14px; "
                               "font-weight: 700; border: none;")
            lay.addWidget(icon)
        text = QVBoxLayout()
        text.setSpacing(0)
        name = ElidedLabel(title)
        name.setStyleSheet("border: none")
        text.addWidget(name)
        if sub:
            text.addWidget(dim(sub))
        lay.addLayout(text, 1)
        if right:
            lay.addWidget(dim(right))


class RowList(QScrollArea):
    """Rows one under another, scrolling inside when there are many."""

    def __init__(self, max_height=180):
        super().__init__()
        self.rows = []
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizeAdjustPolicy(QAbstractScrollArea.SizeAdjustPolicy.AdjustToContents)
        self.setMaximumHeight(max_height)
        self.setStyleSheet("QScrollArea { background: transparent; border: none; } "
                           "QScrollArea > QWidget > QWidget { background: transparent; }")
        inner = QWidget()
        self.box = QVBoxLayout(inner)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(0)
        self.setWidget(inner)

    def set_rows(self, rows):
        clear_layout(self.box)
        self.rows = list(rows)
        for row in self.rows:
            self.box.addWidget(row)

    def titles(self):
        return [r.title for r in self.rows]


class Section(Card):
    """A card whose title opens and closes what is under it. Closed unless it was left open last time."""
    toggled = pyqtSignal()

    def __init__(self, key, title, body, action=None):
        super().__init__()
        self.key, self.title, self.body = key, title, body
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(6, 4, 10, 4)
        self.head = QToolButton()
        self.head.setText(title)
        self.head.setCheckable(True)
        self.head.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.head.setCursor(Qt.CursorShape.PointingHandCursor)
        self.head.setStyleSheet("QToolButton { border: none; background: transparent; font-weight: 600; padding: 6px; }")
        bar.addWidget(self.head)
        self.count = QLabel("")
        self.count.setStyleSheet("background: palette(midlight); color: palette(placeholder-text); border: none; "
                                 "border-radius: 9px; padding: 0 8px; font-weight: 600;")
        self.count.setFixedHeight(18)
        self.count.hide()
        bar.addWidget(self.count)
        bar.addStretch(1)
        if action is not None:
            bar.addWidget(action)
        lay.addLayout(bar)
        lay.addWidget(body)
        self.head.toggled.connect(self.show_body)
        self.head.setChecked(self.saved().get(key, False))
        self.show_body(self.head.isChecked())

    @staticmethod
    def file():
        return f"{config.STATE_DIR}/sections.json"

    def saved(self):
        try:
            with open(self.file()) as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def set_count(self, n):
        self.count.setText(str(n))
        self.count.setVisible(n > 0)

    def show_body(self, on):
        self.head.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self.body.setVisible(on)
        data = self.saved()
        if data.get(self.key, False) != on:
            data[self.key] = on
            try:
                os.makedirs(config.STATE_DIR, exist_ok=True)
                with open(self.file(), "w") as f:
                    json.dump(data, f)
            except OSError:
                pass
        self.toggled.emit()


def scrollable(page):
    """Wrap a page so a small screen can scroll it instead of cutting it off."""
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(page)
    area.setMinimumWidth(page.minimumSizeHint().width() + area.verticalScrollBar().sizeHint().width())
    return area
