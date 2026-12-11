"""What a bug report needs to know about the system: versions and desktop, and nothing personal."""
import os
import platform

from . import __version__
from .util import sh


def rclone_version():
    """"1.66.0" (or whatever rclone prints), or "" if rclone is not there."""
    first = (sh("rclone", "version", timeout=5).stdout or "").splitlines()
    return first[0].replace("rclone", "").strip().lstrip("v") if first and first[0].startswith("rclone") else ""


def distribution():
    try:
        with open("/etc/os-release") as f:
            for line in f:
                if line.startswith("PRETTY_NAME="):
                    return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return platform.system()


def rows(rclone=None):
    """[(label, value)] for the About page and for the text people paste in a report."""
    try:
        from PyQt6.QtCore import PYQT_VERSION_STR, qVersion
        interface = f"Qt {qVersion()} · PyQt {PYQT_VERSION_STR}"
    except ImportError:
        interface = "—"
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "") or "—"
    session = os.environ.get("XDG_SESSION_TYPE", "")
    rclone = rclone_version() if rclone is None else rclone
    return [("CloudTray", __version__), ("rclone", rclone or "—"), ("Python", platform.python_version()),
            ("Interface", interface), ("System", f"{distribution()} · {platform.release()}"),
            ("Desktop", f"{desktop} ({session})" if session else desktop)]


def text(found):
    """The rows as plain lines, ready to paste."""
    return "\n".join(f"{label}: {value}" for label, value in found)
