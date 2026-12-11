"""The icon next to the clock: the cloud with a small badge that says how things are, like OneDrive's.

Nothing extra when all is well, arrows while something syncs, bars when it is paused and a mark when
something needs attention."""
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap

from . import theme
from .widgets import asset_icon, icon_pixmap

SIZES = (16, 22, 24, 32, 48, 64)
BADGES = {"active": ("sync", lambda: theme.accent()), "paused": ("pause", lambda: "#8a939d"),
          "error": ("alert", lambda: theme.danger())}
_cache = {}


def state_of(panels):
    """"error", "active", "paused" or "ok", from the state of every drive panel."""
    states = [p.state for p in panels]
    if any(p.problem for p in panels) or "error" in states:
        return "error"
    if "active" in states:
        return "active"
    if states and all(s == "paused" for s in states):
        return "paused"
    return "ok"


def pixmap(kind, size):
    base = asset_icon("cloudtray-symbolic.svg").pixmap(size, size)
    if kind not in BADGES:
        return base
    name, color = BADGES[kind]
    color = QColor(color())
    d = size * 0.52  # the badge sits at the bottom right corner
    box = QRectF(size - d, size - d, d, d)
    out = QPixmap(base)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawEllipse(box)
    if size >= 22:  # at 16 pixels a dot says it better than a drawing
        glyph = int(d * 0.64)
        ink = "#1b1b1b" if color.lightness() > 150 else "#ffffff"
        painter.drawPixmap(int(box.x() + (d - glyph) / 2), int(box.y() + (d - glyph) / 2), icon_pixmap(name, glyph, ink))
    painter.end()
    return out


def icon(kind):
    key = (kind, theme.is_dark(), theme.accent())
    if key not in _cache:
        built = QIcon()
        for size in SIZES:
            built.addPixmap(pixmap(kind, size))
        _cache[key] = built
    return _cache[key]
