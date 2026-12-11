"""What someone sees before adding the first cloud, and right after it."""
import os

from PyQt6.QtCore import QEvent, Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget

from . import config, theme
from .i18n import t
from .widgets import app_logo, dim, styled

GUIDE = "https://jonsnow7291.github.io/CloudTray/nubes.html"


class WelcomeView(QWidget):
    """The first screen: the cloud in the desktop's accent color, what CloudTray does and one button."""

    def __init__(self, add_cloud):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        lay.addStretch(1)
        self.logo = QLabel()
        self.logo.setFixedSize(96, 96)
        self.logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.paint_logo()
        title = QLabel(t("welcome_title"))
        title.setStyleSheet("font-size: 20pt; font-weight: bold")
        body = dim(t("welcome_body"))
        self.button = styled(QPushButton(t("welcome_add")), "primary")
        self.button.setMinimumHeight(44)
        self.button.setMinimumWidth(220)
        self.button.clicked.connect(add_cloud)
        self.guide = styled(QPushButton(t("welcome_guide")), "link")
        self.guide.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(GUIDE)))
        tip = dim(t("welcome_tray"))
        for widget in (self.logo, title, body, self.button, self.guide, tip):
            if isinstance(widget, QLabel) and widget is not self.logo:
                widget.setWordWrap(True)
                widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lay.addWidget(widget)
            else:
                lay.addWidget(widget, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(2)

    def paint_logo(self):
        accent = theme.accent()
        self.logo.setPixmap(app_logo(96, accent))

    def changeEvent(self, event):
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            self.paint_logo()
        super().changeEvent(event)


def first_launch_pending():
    """True once: when there is no cloud yet and the welcome window has not been opened before."""
    flag = f"{config.STATE_DIR}/welcomed"
    if config.load() or os.path.exists(flag):
        return False
    os.makedirs(config.STATE_DIR, exist_ok=True)
    open(flag, "w").close()
    return True


def next_steps(drive, parent=None):
    """After the first cloud: where it is and how to use it."""
    mode = t("steps_mount" if drive.mode == "mount" else "steps_sync")
    QMessageBox.information(parent, "CloudTray", t("steps_body", name=drive.name,
                                                   path=drive.local.replace(config.HOME, "~"), mode=mode))
