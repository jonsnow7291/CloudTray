"""Optional: sync a drive a few seconds after something changes in its local folder (Linux inotify)."""
import ctypes
import os
import struct
import sys
import time

from PyQt6.QtCore import QObject, QSocketNotifier, QTimer

from . import config
from .i18n import t
from .offline import MARKER
from .util import is_temporary, sd_show, sh

QUIET = 10      # seconds without changes before syncing, so a save in progress is not caught half way
MIN_GAP = 30    # never start two triggered syncs closer than this

CLOSE_WRITE, MOVED_FROM, MOVED_TO, CREATE, DELETE = 0x8, 0x40, 0x80, 0x100, 0x200
ISDIR, OVERFLOW = 0x40000000, 0x4000
MASK = CLOSE_WRITE | MOVED_FROM | MOVED_TO | CREATE | DELETE
_HEADER = struct.Struct("iIII")


# rebuilt by tools and not backed up: not worth watching either (they hold most folders of a code project)
SKIP_IN_BACKUPS = ("node_modules", ".venv", "venv", "__pycache__", ".cache")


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

    def __init__(self, root, skip=()):
        self.skip = set(skip)
        self.libc = ctypes.CDLL(None, use_errno=True)
        self.fd = self.libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "inotify is not available")
        self.root, self.paths = root, {}
        self.deleted = []  # what the last read() saw disappear (not just renamed)
        self.add_tree(root)

    def add_tree(self, top):
        for folder, dirs, _files in os.walk(top):
            dirs[:] = [d for d in dirs if d not in self.skip]
            wd = self.libc.inotify_add_watch(self.fd, os.fsencode(folder), MASK)
            if wd >= 0:
                self.paths[wd] = folder

    def read(self):
        """Paths that changed since the last call (temporary files are ignored)."""
        changed, gone, arrived = [], {}, set()
        self.deleted = []
        while True:
            try:
                data = os.read(self.fd, 65536)
            except BlockingIOError:
                self.deleted = [path for path, cookie in gone.items() if not cookie or cookie not in arrived]
                return changed
            offset = 0
            while offset < len(data):
                wd, mask, cookie, length = _HEADER.unpack_from(data, offset)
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
                if name in self.skip:
                    continue
                if mask & ISDIR and mask & (CREATE | MOVED_TO):
                    self.add_tree(path)
                elif mask & CREATE:
                    continue  # a new file counts when it is closed
                relative = os.path.relpath(path, self.root)
                if name != MARKER and not is_temporary(relative):
                    changed.append(path)
                    if mask & (DELETE | MOVED_FROM):
                        gone[path] = cookie
                if mask & MOVED_TO:
                    arrived.add(cookie)  # same cookie as its MOVED_FROM: a rename, not a deletion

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
    def __init__(self, drive, parent=None, quiet=QUIET, gap=MIN_GAP, skip=()):
        super().__init__(parent)
        self.drive, self.watcher, self.notifier, self.skip = drive, None, None, skip
        self.debounce = Debounce(quiet, gap)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        self.timer.start(2000)
        self.check()

    def start(self):
        try:
            self.watcher = TreeWatcher(self.drive.local, self.skip)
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


BIG_FILES, BIG_BYTES = 2000, 1_000_000_000


def is_big(folder, files=BIG_FILES, size=BIG_BYTES):
    """True if backing it up on every save would be costly. Stops counting as soon as it knows."""
    count = total = 0
    for root, dirs, names in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in SKIP_IN_BACKUPS]
        for name in names:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                continue
            count += 1
            if count > files or total > size:
                return True
    return False


class BackupTarget:
    """A backup seen as something InstantSync can watch and start."""

    def __init__(self, b):
        self.id, self.local, self.sync_unit, self.timer_unit = f"backup-{b.id}", b.source, b.unit, b.timer


class DeleteWarning(QObject):
    """The first time something is deleted in a synced folder, say that it also goes from the cloud. Once."""

    def __init__(self, drive, tray, parent=None):
        super().__init__(parent)
        self.drive, self.tray, self.watcher = drive, tray, None
        self.flag = f"{config.CONFIG_DIR}/{drive.id}.delete-warned"
        if os.path.exists(self.flag) or not os.path.isdir(drive.local):
            return
        try:
            self.watcher = TreeWatcher(drive.local)
        except OSError:
            return
        self.notifier = QSocketNotifier(self.watcher.fd, QSocketNotifier.Type.Read, self)
        self.notifier.activated.connect(self.read)

    def read(self, *_):
        self.watcher.read()
        if not self.watcher.deleted:
            return
        # a running sync removes what was deleted in the cloud: that is not you
        if sd_show(self.drive.sync_unit, "ActiveState").get("ActiveState") in ("activating", "active"):
            return
        self.warn()

    def warn(self):
        os.makedirs(config.CONFIG_DIR, exist_ok=True)
        open(self.flag, "w").close()
        self.notifier.setEnabled(False)
        self.watcher.close()
        self.watcher = None
        sh("notify-send", "-a", "CloudTray", "-i", "dialog-warning", "-u", "critical",
           t("n_delete_title", name=self.drive.name), t("n_delete_body"))
