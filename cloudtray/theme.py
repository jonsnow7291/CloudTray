"""Colors that stay readable on both light and dark themes.

Almost everything takes its colors from the user's palette (`palette(base)`, `palette(highlight)`... in style
sheets), so it follows the theme and the accent color of the desktop. Only the status colors need a fixed value,
and those switch between a light-theme and a dark-theme shade."""
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication


def is_dark():
    app = QApplication.instance()
    return app is not None and app.palette().color(QPalette.ColorRole.Window).lightness() < 128


def danger():
    """Red for warnings and destructive buttons: darker on light windows, lighter on dark ones."""
    return "#ff7b6e" if is_dark() else "#c0392b"


def ok():
    """Green for what is working."""
    return "#5fd49a" if is_dark() else "#1a7f4b"


def accent():
    """The accent color the user chose for the desktop."""
    app = QApplication.instance()
    return (app.palette().color(QPalette.ColorRole.Highlight) if app else QColor("#2563eb")).name()


def rgba(color, alpha):
    """`color` ("#rrggbb") as a style-sheet color with some transparency, for soft backgrounds."""
    c = QColor(color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"


def muted():
    """Color of the secondary text."""
    app = QApplication.instance()
    return (app.palette().color(QPalette.ColorRole.PlaceholderText) if app else QColor("#7f8c8d")).name()
