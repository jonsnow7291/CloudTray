"""Optional: when Dolphin enters a mount, show its offline copies in a split view (talks to Dolphin over D-Bus)."""
import os
from urllib.parse import quote

from PyQt6.QtCore import QMetaType, QObject, QTimer
from PyQt6.QtDBus import QDBus, QDBusArgument, QDBusConnection, QDBusMessage

from . import config

INTERFACE = "org.kde.dolphin.MainWindow"
WINDOW = "/dolphin/Dolphin_1"
TIMEOUT = 300  # ms, so a frozen Dolphin cannot freeze the tray


def _flag():
    return f"{config.CONFIG_DIR}/autosplit"


def enabled():
    return os.path.exists(_flag())


def set_enabled(value):
    if value:
        os.makedirs(config.CONFIG_DIR, exist_ok=True)
        open(_flag(), "a").close()
    elif enabled():
        os.remove(_flag())


def entered(was_inside, inside, copy_open):
    """Open only on the way in, and never if the copy is already on screen."""
    return inside and not was_inside and not copy_open


def string_list(values):
    """A D-Bus array of strings: PyQt would send a plain list as an array of variants, which Dolphin rejects."""
    argument = QDBusArgument()
    argument.add(list(values), QMetaType.Type.QStringList.value)
    return argument


class DolphinBus:
    def __init__(self):
        self.bus = QDBusConnection.sessionBus()

    def windows(self):
        names = self.bus.interface().registeredServiceNames().value() or []
        return [n for n in names if n.startswith("org.kde.dolphin-")]

    def call(self, service, method, *args):
        message = QDBusMessage.createMethodCall(service, WINDOW, INTERFACE, method)
        message.setArguments([string_list(a) if isinstance(a, list) else a for a in args])
        reply = self.bus.call(message, QDBus.CallMode.Block, TIMEOUT)
        if reply.type() != QDBusMessage.MessageType.ReplyMessage:
            return None
        return reply.arguments()[0] if reply.arguments() else True


class AutoSplit(QObject):
    def __init__(self, pairs, parent=None, bus=None):
        """`pairs` is [(mount folder, folder with its offline copies)]."""
        super().__init__(parent)
        self.pairs = [("file://" + quote(a), "file://" + quote(b), b) for a, b in pairs]
        self.bus = bus or DolphinBus()
        self.inside = {}  # (window, mount) -> was it open at the last look
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        if self.pairs:
            self.timer.start(1000)

    def check(self):
        # no D-Bus traffic at all unless the option is on and some offline copy exists
        pairs = [p for p in self.pairs if os.path.isdir(p[2])] if enabled() else []
        if not pairs:
            self.inside.clear()
            return
        for window in self.bus.windows():
            for mount, copy, _folder in pairs:
                inside = self.bus.call(window, "isUrlOpen", mount)
                if inside is None:
                    continue
                was = self.inside.get((window, mount), False)
                self.inside[(window, mount)] = inside
                if inside and not was \
                        and entered(was, inside, self.bus.call(window, "isUrlOpen", copy)):
                    self.bus.call(window, "openDirectories", [mount, copy], True)
