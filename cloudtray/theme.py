"""Colors that stay readable on both light and dark themes."""
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import QApplication


def danger():
    """Red for warnings and destructive buttons: darker on light windows, lighter on dark ones."""
    app = QApplication.instance()
    dark = app is not None and app.palette().color(QPalette.ColorRole.Window).lightness() < 128
    return "#ff7b6e" if dark else "#c0392b"
