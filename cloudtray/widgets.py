"""Shared pieces of the panels: cards, status pill, rows, collapsible sections and buttons.

Colors come from the user's palette (`palette(...)` in the style sheets), so they follow the desktop theme."""
import hashlib
import json
import os
from pathlib import Path

from PyQt6.QtCore import (pyqtSignal, QByteArray, QEasingCurve, QEvent, QObject, QRect, QRectF, QSize, Qt, QTimer,
                          QVariantAnimation)
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QScrollArea, QToolButton,
    QVBoxLayout, QWidget,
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


# ---------------------------------------------------------------- how things react to the user
ANIMATIONS = os.environ.get("CLOUDTRAY_NO_ANIMATION") != "1"  # CLOUDTRAY_NO_ANIMATION=1 turns the motion off
FAST, SLOW = 130, 190  # milliseconds: color changes, opening and closing
NO_LIMIT = 16777215  # Qt's "no maximum size"
KEYBOARD = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason, Qt.FocusReason.ShortcutFocusReason)


def role(name):
    return QApplication.palette().color(getattr(QPalette.ColorRole, name))


def mix(a, b, amount):
    """`a` moved towards `b` by `amount` (0 to 1)."""
    amount = max(0.0, min(1.0, amount))
    return QColor(*(round(x + (y - x) * amount) for x, y in ((a.red(), b.red()), (a.green(), b.green()),
                                                              (a.blue(), b.blue()), (a.alpha(), b.alpha()))))


def css(color):
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {color.alpha() / 255:.3f})"


def faded(color, alpha):
    c = QColor(color)
    c.setAlphaF(alpha)
    return c


def along(level, *stops):
    """The value between the stops that `level` (0, 1, 2...) is at."""
    level = max(0.0, min(float(len(stops) - 1), level))
    i = min(int(level), len(stops) - 2)
    return mix(stops[i], stops[i + 1], level - i)


class Fx(QObject):
    """Moves a widget between its resting, hovered and pressed looks without a jump.

    `look(level, ring, enabled)` returns the style sheet for a point between the looks (0 resting, 1 hovered,
    2 pressed); `ring` is True while the widget has the keyboard focus."""

    def __init__(self, widget, look):
        super().__init__(widget)
        self.widget, self.look = widget, look
        self.level, self.hovered, self.pressed, self.ring = 0.0, False, False, False
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(FAST)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.valueChanged.connect(self.paint)
        widget.installEventFilter(self)
        self.paint(0.0)

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Type.Enter:
            self.hovered = True
        elif kind == QEvent.Type.Leave:
            self.hovered = self.pressed = False
        elif kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self.pressed = True
        elif kind == QEvent.Type.MouseButtonRelease:
            self.pressed = False
        elif kind == QEvent.Type.FocusIn:
            self.ring = event.reason() in KEYBOARD
        elif kind == QEvent.Type.FocusOut:
            self.ring = False
        elif kind != QEvent.Type.EnabledChange:
            return False
        self.retarget()
        return False

    def retarget(self):
        goal = 2.0 if self.pressed else 1.0 if self.hovered else 0.0
        if not ANIMATIONS:
            self.paint(goal)
            return
        self.anim.stop()
        self.anim.setStartValue(self.level)
        self.anim.setEndValue(goal)
        self.anim.start()

    def paint(self, level):
        self.level = float(level)
        self.widget.setStyleSheet(self.look(self.level, self.ring, self.widget.isEnabled()))


def look_button(kind):
    def look(level, ring, enabled):
        accent, text_on_accent = role("Highlight"), role("HighlightedText")
        width = 2 if ring else 1  # the border keeps its room, so nothing moves when it appears
        pad = f"{8 - (width - 1)}px {16 - (width - 1)}px"
        edge = css(accent) if ring else None
        if kind == "primary":
            bg = along(level, accent, mix(accent, QColor("white"), 0.14), mix(accent, QColor("black"), 0.16))
            if not enabled:
                bg = role("Mid")
            return (f"QPushButton {{ background: {css(bg)}; color: {css(text_on_accent)}; "
                    f"border: {width}px solid {edge or css(bg)}; border-radius: 8px; padding: {pad}; font-weight: 600; }}")
        if kind == "secondary":
            base, line = role("Base"), role("Mid")
            bg = along(level, base, mix(base, accent, 0.09), mix(base, accent, 0.2))
            border = along(level, line, mix(line, accent, 0.6), accent)
            color = role("WindowText") if enabled else role("Mid")
            return (f"QPushButton {{ background: {css(bg)}; color: {css(color)}; border: {width}px solid "
                    f"{edge or css(border)}; border-radius: 8px; padding: {pad}; }}")
        tone = QColor(theme.danger()) if kind == "danger" else accent
        rest = tone if kind == "danger" else role("PlaceholderText")
        color = along(level, rest, tone if kind == "danger" else role("WindowText"))
        bg = along(level, faded(tone, 0.0), faded(tone, 0.10), faded(tone, 0.20))
        if not enabled:
            color, bg = role("Mid"), faded(tone, 0.0)
        return (f"QPushButton {{ background: {css(bg)}; color: {css(color)}; border: {width}px solid "
                f"{edge or 'transparent'}; border-radius: 7px; padding: {5 - (width - 1)}px {8 - (width - 1)}px; }}")
    return look


def styled(button, kind="secondary"):
    """Give a button one of the looks (primary, secondary, link, danger) that answers to the pointer and the keyboard."""
    Fx(button, look_button(kind))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


class BadgeButton(QPushButton):
    """A button with a small red number after its text, for what has piled up (errors, for example)."""
    GAP = 8

    def __init__(self, text):
        super().__init__(text)
        self.base, self.count = text, 0

    def pill_text(self):
        return "99+" if self.count > 99 else str(self.count)

    def pill_font(self):
        font = QFont(self.font())
        font.setBold(True)
        font.setPointSizeF(max(7.0, font.pointSizeF() - 1.5))
        return font

    def pill_width(self):
        return max(18, QFontMetrics(self.pill_font()).horizontalAdvance(self.pill_text()) + 12)

    def set_count(self, n):
        if n == self.count:
            return
        self.count = n
        space = self.fontMetrics().horizontalAdvance(" ") or 4
        # spaces after the text leave room for the number, which is drawn over them
        self.setText(self.base + " " * (-(-(self.GAP + self.pill_width()) // space)) if n else self.base)
        self.updateGeometry()
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.count:
            return
        width, height = self.pill_width(), 18
        total = self.fontMetrics().horizontalAdvance(self.base) + self.GAP + width
        x = (self.width() - total) / 2 + self.fontMetrics().horizontalAdvance(self.base) + self.GAP
        box = QRectF(x, (self.height() - height) / 2, width, height)
        color = QColor(theme.danger())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(box, height / 2, height / 2)
        painter.setPen(QColor("#1b1b1b") if color.lightness() > 140 else QColor("white"))
        painter.setFont(self.pill_font())
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, self.pill_text())
        painter.end()


def look_card(level, ring, enabled):
    base = role("Base")
    return (f"QFrame#card {{ background: {css(mix(base, role('Highlight'), 0.035 * level))}; "
            f"border: 1px solid {css(mix(role('Mid'), role('Highlight'), 0.5 * level))}; border-radius: 12px; }}")


def look_row(level, ring, enabled):
    return (f"QWidget#row {{ border-top: 1px solid palette(midlight); "
            f"background: {css(faded(role('Highlight'), 0.08 * min(level, 1.0)))}; }}")


def look_head(level, ring, enabled):
    tone = role("Highlight")
    return (f"QToolButton {{ border: none; font-weight: 600; padding: 6px; border-radius: 8px; "
            f"background: {css(along(level, faded(tone, 0.0), faded(tone, 0.10), faded(tone, 0.18)))}; }}")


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

    def __init__(self, hover=False):
        super().__init__()
        self.setObjectName("card")
        if hover:  # its border warms up under the pointer
            Fx(self, look_card)
        else:
            self.setStyleSheet("QFrame#card { background: palette(base); border: 1px solid palette(mid); "
                               "border-radius: 12px; }")


STATE_ICONS = {"ok": "check", "error": "alert", "paused": "pause", "active": "sync"}


class Pill(QFrame):
    """Status of a drive as a small rounded label: green when it works, the accent while busy, red on trouble."""

    def __init__(self):
        super().__init__()
        self.setObjectName("pill")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 3, 12, 3)
        lay.setSpacing(5)
        self.icon = QLabel()
        self.icon.setFixedSize(14, 14)
        self.label = QLabel()
        lay.addWidget(self.icon)
        lay.addWidget(self.label)
        self.icon_name = ""

    def text(self):
        return self.label.text()

    def show_state(self, text, kind, icon=None):
        color = {"ok": theme.ok(), "error": theme.danger(), "paused": theme.muted()}.get(kind, theme.accent())
        self.icon_name = icon or STATE_ICONS.get(kind, "sync")
        self.icon.setPixmap(icon_pixmap(self.icon_name, 14, color))
        self.label.setText(text)
        self.label.setStyleSheet(f"color: {color}; font-weight: 600; background: transparent;")
        self.setStyleSheet(f"QFrame#pill {{ background: {theme.rgba(color, 0.16)}; border-radius: 11px; }}")


def status_label():
    return Pill()


class StatTile(Card):
    """A figure with its label and, when it has a limit, a thin bar showing how much of it is used."""

    def __init__(self, label):
        super().__init__(hover=True)
        self.fill = QVariantAnimation(self)
        self.fill.setDuration(450)
        self.fill.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.fill.valueChanged.connect(lambda v: self.bar.setValue(int(v)))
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
        was_hidden = not self.bar.isVisible()
        self.bar.setVisible(fraction is not None)
        if fraction is None:
            return
        goal = max(5, int(min(1.0, max(0.0, fraction)) * 1000)) if fraction > 0 else 0
        self.fill.stop()
        if not ANIMATIONS or not self.isVisible():
            self.bar.setValue(goal)
            return
        self.fill.setStartValue(0 if was_hidden else self.bar.value())  # it grows from empty the first time
        self.fill.setEndValue(goal)
        self.fill.start()


# Icons of the services, one color, so they take the color of the theme. They are Simple Icons (CC0); the
# trademarks belong to their owners and the icons only say which service a cloud is.
CLOUD_ICONS = (("drive.google", "googledrive"), ("onedrive", "onedrive"), ("dropbox", "dropbox"), ("proton", "protondrive"))


def cloud_icon_name(d):
    web = (d.web or "").lower()
    return next((name for needle, name in CLOUD_ICONS if needle in web), None)


def _render(svg, size):
    ratio = QApplication.primaryScreen().devicePixelRatio() if QApplication.primaryScreen() else 1.0
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.GlobalColor.transparent)
    pm.setDevicePixelRatio(ratio)
    painter = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, size, size))
    painter.end()
    return pm


def _glyph(name, color, size):
    """The icon of a service painted in one color, `size` pixels wide."""
    return _render((ASSETS / "clouds" / f"{name}.svg").read_text().replace("<path", f'<path fill="{color}"'), size)


def app_logo(size, color=None):
    """The CloudTray cloud in the accent color of the desktop (or `color`)."""
    color = color or theme.accent()
    return _render((ASSETS / "cloudtray.svg").read_text().replace("#3d8bfd", color), size)


def icon_pixmap(name, size=16, color=None):
    """A small line icon (check, alert, arrow-up...) in `color`, by default the text color of the theme."""
    color = color or QApplication.palette().color(QPalette.ColorRole.WindowText).name()
    return _render((ASSETS / "icons" / f"{name}.svg").read_text().replace("currentColor", color), size)


def icon(name, size=16, color=None):
    return QIcon(icon_pixmap(name, size, color))


def icon_label(name, size=14, color=None):
    """A label that shows a line icon."""
    lab = QLabel()
    lab.setFixedSize(size, size)
    lab.setPixmap(icon_pixmap(name, size, color))
    return lab


def drive_pixmap(d, size, tile=True):
    """Logo of a cloud: its service icon in the accent color of the desktop on a soft tile (or alone, in the text
    color, for small places such as tabs). Clouds of other services get a badge with their initial."""
    name = cloud_icon_name(d)
    if name is None:
        return badge(d.name, size)
    palette = QApplication.palette()
    if not tile:
        return _glyph(name, palette.color(QPalette.ColorRole.WindowText).name(), size)
    accent = palette.color(QPalette.ColorRole.Highlight)
    ratio = palette.color(QPalette.ColorRole.Window).lightness()  # a dark theme needs a stronger tile
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    tint = QColor(accent)
    tint.setAlpha(60 if ratio < 128 else 40)
    painter.setBrush(tint)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(0, 0, size, size, size * 0.25, size * 0.25)
    inner = int(size * 0.56)
    painter.drawPixmap((size - inner) // 2, (size - inner) // 2, _glyph(name, accent.name(), inner))
    painter.end()
    return pm


class DriveLogo(QLabel):
    """The logo of a cloud, repainted when the desktop theme or accent color changes."""

    def __init__(self, d, size=44):
        super().__init__()
        self.d, self.px = d, size
        self.setFixedSize(size, size)
        self._paint()

    def _paint(self):
        self.setPixmap(drive_pixmap(self.d, self.px))

    def changeEvent(self, event):
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            self._paint()
        super().changeEvent(event)


def title_row(d, status, subtitle=""):
    """Badge, name (with a line under it) and the status pill on the right."""
    row = QHBoxLayout()
    row.setSpacing(12)
    row.addWidget(DriveLogo(d, 44))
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

    def __init__(self, title, sub="", right="", icon="", tint=None, tip=""):
        super().__init__()
        self.title, self.icon_name = title, icon
        self.setObjectName("row")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        Fx(self, look_row)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)
        if icon:
            color = tint or theme.accent()
            circle = QLabel()
            circle.setFixedSize(28, 28)
            circle.setAlignment(Qt.AlignmentFlag.AlignCenter)
            circle.setPixmap(icon_pixmap(icon, 15, color))
            circle.setStyleSheet(f"background: {theme.rgba(color, 0.16)}; border-radius: 14px; border: none;")
            lay.addWidget(circle)
        text = QVBoxLayout()
        text.setSpacing(0)
        name = ElidedLabel(title)
        name.setStyleSheet("border: none")
        if tip:
            name.setToolTip(tip)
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
        self.setMaximumHeight(max_height)
        self.setStyleSheet("QScrollArea { background: transparent; border: none; } "
                           "QScrollArea > QWidget > QWidget { background: transparent; }")
        inner = QWidget()
        self.box = QVBoxLayout(inner)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(0)
        self.setWidget(inner)

    def wanted_height(self):
        """As tall as its rows, up to the limit: Qt's own adjust-to-contents answers 0 here, so it is worked out."""
        return min(self.widget().sizeHint().height() + 2 * self.frameWidth(), self.maximumHeight())

    def sizeHint(self):
        return QSize(self.widget().sizeHint().width(), self.wanted_height())

    def minimumSizeHint(self):
        return QSize(0, self.wanted_height())  # no scroll bar until the limit is reached

    def set_rows(self, rows):
        clear_layout(self.box)
        self.rows = list(rows)
        for row in self.rows:
            self.box.addWidget(row)
        # rows that arrive after the list is on screen change how tall it wants to be; its parent has to hear it
        self.updateGeometry()
        QTimer.singleShot(0, self.updateGeometry)

    def titles(self):
        return [r.title for r in self.rows]


class Section(Card):
    """A card whose title opens and closes what is under it. Closed unless it was left open last time."""
    toggled = pyqtSignal()

    def __init__(self, key, title, body, action=None):
        super().__init__(hover=True)
        self.key, self.title, self.body = key, title, body
        self.snap = QLabel()  # a picture of the content, which is what moves while the section opens or closes
        self.snap.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.snap.hide()
        self.shot, self.full, self.opening = None, 0, False
        self.slide = QVariantAnimation(self)
        self.slide.setDuration(SLOW)
        self.slide.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.slide.valueChanged.connect(lambda v: self.snap.setFixedHeight(int(v)))
        self.slide.finished.connect(self.slid)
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
        Fx(self.head, look_head)
        bar.addWidget(self.head)
        self.count = QLabel("")
        self.count.setStyleSheet("background: palette(midlight); color: palette(placeholder-text); border: none; "
                                 "border-radius: 9px; padding: 0 8px; font-weight: 600;")
        self.count.setFixedHeight(18)
        self.count.hide()
        bar.addWidget(self.count)
        bar.addStretch(1)
        for button in (action if isinstance(action, (list, tuple)) else [] if action is None else [action]):
            bar.addWidget(button)
        lay.addLayout(bar)
        lay.addWidget(body)
        lay.addWidget(self.snap)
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
        data = self.saved()
        if data.get(self.key, False) != on:
            data[self.key] = on
            try:
                os.makedirs(config.STATE_DIR, exist_ok=True)
                with open(self.file(), "w") as f:
                    json.dump(data, f)
            except OSError:
                pass
        if not ANIMATIONS or not self.isVisible():
            self.slide.stop()
            self.snap.hide()
            self.body.setVisible(on)
            self.toggled.emit()
            return
        self.opening = on
        if self.snap.isVisible():  # changed its mind half way: go the other way from where it is
            start = self.snap.height()
        else:
            # Squeezing the real content would make its lists reflow and show scroll bars at every step, so a
            # picture of it, cut at the height that goes up or down, is what moves.
            self.body.setVisible(True)
            self.layout().activate()
            self.full, self.shot = self.body.height(), self.body.grab()
            self.body.setVisible(False)
            self.snap.setPixmap(self.shot)
            self.snap.setFixedHeight(0 if on else self.full)
            self.snap.show()
            start = 0 if on else self.full
        self.slide.stop()
        self.slide.setStartValue(start)
        self.slide.setEndValue(self.full if on else 0)
        self.slide.start()

    def slid(self):
        self.snap.hide()
        self.body.setVisible(self.opening)
        self.toggled.emit()  # the window follows once the movement is over


def scrollable(page):
    """Wrap a page so a small screen can scroll it instead of cutting it off."""
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(page)
    area.setMinimumWidth(page.minimumSizeHint().width() + area.verticalScrollBar().sizeHint().width())
    return area
