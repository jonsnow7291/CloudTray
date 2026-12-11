"""Follows the transfers of a mount through rclone's remote-control API."""
import threading
import time

from PyQt6.QtCore import pyqtSignal, QObject, QTimer

from . import activity, downloads
from .i18n import t


class TransferMonitor(QObject):
    """Asks rclone which files are being transferred and raises notifications for slow ones.

    Every second while something transfers, every IDLE_MS while nothing does."""
    BUSY_MS, IDLE_MS = 1000, 3000
    updated = pyqtSignal(object)
    _fetched = pyqtSignal(object)

    def __init__(self, d, parent=None):
        super().__init__(parent)
        self.d = d
        self.tracker = downloads.NotifyTracker()
        self.ids = {}
        self.uploads = {}  # name -> size of the uploads seen in the last poll
        self.busy = False
        self._fetched.connect(self._on_fetched)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(self.IDLE_MS)

    def poll(self):
        if self.busy:
            return
        self.busy = True
        threading.Thread(target=lambda: self._fetched.emit(downloads.transfers(self.d)), daemon=True).start()

    def _on_fetched(self, rows):
        self.busy = False
        self.timer.setInterval(self.BUSY_MS if rows else self.IDLE_MS)
        was = self.uploads
        self.uploads = {r["name"]: r["size"] for r in rows if r["upload"]}
        for name, size in was.items():
            if name not in self.uploads:
                activity.record(self.d, "uploaded", name, size)
        up = set(was) | set(self.uploads)
        for kind, name, pct, text in self.tracker.step(rows, time.time()):
            if kind == "update":
                self.ids[name] = downloads.notify(t("n_ul_title" if name in up else "n_dl_title", name=name), text, pct, self.ids.get(name))
            else:
                downloads.notify(t("n_ul_done" if name in up else "n_dl_done", name=name), "", 100, self.ids.pop(name, None), final=True)
        self.updated.emit(rows)
