"""Optional: sync a drive a few seconds after something changes in its local folder (Linux inotify)."""
import ctypes
import os
import struct
import sys
import time

from PyQt6.QtCore import QObject, QSocketNotifier, QTimer

from . import config
from .offline import MARKER
from .util import is_temporary, sd_show, sh

QUIET = 10      # seconds without changes before syncing, so a save in progress is not caught half way
MIN_GAP = 30    # never start two triggered syncs closer than this

CLOSE_WRITE, MOVED_FROM, MOVED_TO, CREATE, DELETE = 0x8, 0x40, 0x80, 0x100, 0x200
ISDIR, OVERFLOW = 0x40000000, 0x4000
MASK = CLOSE_WRITE | MOVED_FROM | MOVED_TO | CREATE | DELETE
_HEADER = struct.Struct("iIII")


def _flag(drive):
    return f"{config.CONFIG_DIR}/{drive.id}.instant"


def enabled(drive):
    return os.path.exists(_flag(drive))


def set_enabled(drive, value):
    if value:
        os.makedirs(config.CONFIG_DIR, exist_ok=True)
        open(_flag(drive), "a").close()
    elif enabled(drive):
        os.remove(_flag(drive))


class TreeWatcher:
    """inotify watches on a folder and all its subfolders."""

    def __init__(self, root):
        self.libc = ctypes.CDLL(None, use_errno=True)
        self.fd = self.libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "inotify is not available")
        self.root, self.paths = root, {}
        self.add_tree(root)

    def add_tree(self, top):
        for folder, _dirs, _files in os.walk(top):
            wd = self.libc.inotify_add_watch(self.fd, os.fsencode(folder), MASK)
            if wd >= 0:
                self.paths[wd] = folder

    def read(self):
        """Paths that changed since the last call (temporary files are ignored)."""
        changed = []
        while True:
            try:
                data = os.read(self.fd, 65536)
            except BlockingIOError:
                return changed
            offset = 0
            while offset < len(data):
                wd, mask, _cookie, length = _HEADER.unpack_from(data, offset)
                offset += _HEADER.size
                name = os.fsdecode(data[offset:offset + length].rstrip(b"\0"))
                offset += length
                if mask & OVERFLOW:
                    changed.append(self.root)
                    continue
                folder = self.paths.get(wd)
                if folder is None or not name:
                    continue
                path = os.path.join(folder, name)
                if mask & ISDIR and mask & (CREATE | MOVED_TO):
                    self.add_tree(path)
                elif mask & CREATE:
                    continue  # a new file counts when it is closed
                relative = os.path.relpath(path, self.root)
                if name != MARKER and not is_temporary(relative):
                    changed.append(path)

    def close(self):
        os.close(self.fd)


class Debounce:
    """Decides when to start a sync (pure logic).

    Changes seen while a sync runs may be the sync's own downloads or something you saved meanwhile. They simply
    ask for one more run afterwards: a run with nothing to do changes nothing, so it cannot loop.
    """

    def __init__(self, quiet=QUIET, gap=MIN_GAP):
        self.quiet, self.gap = quiet, gap
        self.pending, self.last_start = None, float("-inf")

    def changed(self, now):
        self.pending = now

    def due(self, now, syncing, paused):
        if self.pending is None or syncing or paused:
            return False
        if now - self.pending < self.quiet or now - self.last_start < self.gap:
            return False
        self.pending, self.last_start = None, now
        return True


class InstantSync(QObject):
    def __init__(self, drive, parent=None):
        super().__init__(parent)
        self.drive, self.watcher, self.notifier = drive, None, None
        self.debounce = Debounce()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        self.timer.start(2000)
        self.check()

    def start(self):
        try:
            self.watcher = TreeWatcher(self.drive.local)
        except OSError as e:
            print("instant sync:", e, file=sys.stderr, flush=True)
            return
        self.notifier = QSocketNotifier(self.watcher.fd, QSocketNotifier.Type.Read, self)
        self.notifier.activated.connect(self.read)

    def stop(self):
        self.notifier.setEnabled(False)
        self.notifier.deleteLater()
        self.watcher.close()
        self.watcher = self.notifier = None
        self.debounce.pending = None

    def read(self, *_):
        if self.watcher and self.watcher.read():
            self.debounce.changed(time.monotonic())

    def check(self):
        wanted = enabled(self.drive) and os.path.isdir(self.drive.local)
        if wanted and not self.watcher:
            self.start()
        elif not wanted and self.watcher:
            self.stop()
        if not self.watcher or self.debounce.pending is None:
            return  # nothing changed: do not even ask systemd
        syncing = sd_show(self.drive.sync_unit, "ActiveState").get("ActiveState") in ("activating", "active")
        paused = sh("systemctl", "--user", "is-active", self.drive.timer_unit).stdout.strip() != "active"
        if self.debounce.due(time.monotonic(), syncing, paused):
            sh("systemctl", "--user", "start", "--no-block", self.drive.sync_unit)
