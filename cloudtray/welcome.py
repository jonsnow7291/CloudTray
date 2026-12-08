"""What someone sees before adding the first cloud, and right after it."""
import os

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices, QIcon
from PyQt6.QtWidgets import QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget

from . import config
from .i18n import t

GUIDE = "https://jonsnow7291.github.io/CloudTray/nubes.html"
LOGO = os.path.join(os.path.dirname(__file__), "assets", "cloudtray.svg")


class WelcomeView(QWidget):
    def __init__(self, add_cloud):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.addStretch(1)
        logo = QLabel()
        logo.setPixmap(QIcon(LOGO).pixmap(96, 96))
        title = QLabel(t("welcome_title"))
        title.setStyleSheet("font-size: 20pt; font-weight: bold")
        body = QLabel(t("welcome_body"))
        self.button = QPushButton(t("welcome_add"))
        self.button.setMinimumHeight(44)
        self.button.setStyleSheet("QPushButton { background: #1b5fd0; color: white; border: none; border-radius: 8px; "
                                  "padding: 8px 28px; font-weight: bold }")
        self.button.clicked.connect(add_cloud)
        guide = QPushButton(t("welcome_guide"))
        guide.setFlat(True)
        guide.setStyleSheet("color: #3d8bfd; text-decoration: underline")
        guide.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(GUIDE)))
        tip = QLabel(t("welcome_tray"))
        tip.setStyleSheet("font-size: 9pt")
        for widget in (logo, title, body, self.button, guide, tip):
            if isinstance(widget, QLabel):
                widget.setWordWrap(widget is not logo)
                widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lay.addWidget(widget)
            else:
                lay.addWidget(widget, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(2)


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
