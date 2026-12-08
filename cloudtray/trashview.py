"""The "Trash" view of a Google Drive mount."""
import os
import threading
import time

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (QHBoxLayout, QHeaderView, QLabel, QLineEdit, QProgressBar, QPushButton, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout, QWidget)

from . import actions, activity, downloads, errors, trash
from .i18n import t
from .util import human_size


class TrashView(QWidget):
    loaded = pyqtSignal(object, str)    # files, error
    restored = pyqtSignal(str, str)     # restored path, error

    def __init__(self, d):
        super().__init__()
        self.d, self.busy, self.ever = d, False, False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        hint = QLabel(t("trash_hint"))
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.search = QLineEdit()
        self.search.setPlaceholderText(t("trash_search"))
        self.search.textChanged.connect(self.filter)
        lay.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setHeaderLabels([t("col_name"), t("col_folder"), t("col_size"), t("col_modified")])
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.setColumnWidth(1, 110)
        self.tree.setMinimumHeight(220)
        self.tree.itemSelectionChanged.connect(self.update_buttons)
        lay.addWidget(self.tree, 1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.bar = QProgressBar()  # rclone gives no percentage here: show that it is alive and for how long
        self.bar.setRange(0, 0)
        self.bar.setTextVisible(False)
        self.bar.hide()
        lay.addWidget(self.bar)
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.tick)
        row = QHBoxLayout()
        self.b_restore, self.b_reload = QPushButton(t("restore")), QPushButton(t("reload"))
        self.b_restore.clicked.connect(self.restore)
        self.b_reload.clicked.connect(self.load)
        row.addWidget(self.b_restore)
        row.addWidget(self.b_reload)
        lay.addLayout(row)
        self.loaded.connect(self.on_loaded)
        self.restored.connect(self.on_restored)
        self.update_buttons()

    def showEvent(self, event):
        super().showEvent(event)
        if not self.ever:  # asking Drive takes a few seconds: only when the view is first opened
            self.load()

    def update_buttons(self):
        self.b_restore.setEnabled(not self.busy and bool(self.tree.selectedItems()))
        self.b_reload.setEnabled(not self.busy)

    def run(self, message, work):
        self.busy = True
        self.message, self.started = message, time.monotonic()
        self.status.setText(message)
        self.bar.show()
        self.clock.start(1000)
        self.update_buttons()
        threading.Thread(target=work, daemon=True).start()

    def tick(self):
        seconds = int(time.monotonic() - self.started)
        slow = f" {t('trash_slow')}" if seconds >= 30 else ""
        self.status.setText(f"{self.message} {seconds} s{slow}")

    def finished(self):
        self.busy = False
        self.clock.stop()
        self.bar.hide()

    def load(self):
        if self.busy:
            return
        self.ever = True

        def work():
            try:
                self.loaded.emit(trash.listing(self.d), "")
            except Exception as e:
                self.loaded.emit([], errors.explain(e))

        self.run(t("trash_loading"), work)

    def on_loaded(self, files, error):
        self.finished()
        self.tree.clear()
        for f in files:
            size = human_size(f["size"]) if f["size"] >= 0 else "—"
            item = QTreeWidgetItem(self.tree, [os.path.basename(f["path"]), os.path.dirname(f["path"]) or "/",
                                               size, f["modified"]])
            item.setIcon(0, QIcon.fromTheme("user-trash"))
            item.setToolTip(0, f["path"])
            item.setData(0, Qt.ItemDataRole.UserRole, f)
        self.status.setText(error or (t("files", n=len(files)) if files else t("trash_empty")))
        self.filter()
        self.update_buttons()

    def filter(self):
        wanted = self.search.text().lower()
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            item.setHidden(wanted not in item.data(0, Qt.ItemDataRole.UserRole)["path"].lower())

    def restore(self):
        chosen = self.tree.selectedItems()
        if not chosen or self.busy:
            return
        f = chosen[0].data(0, Qt.ItemDataRole.UserRole)
        self.restoring_id = f["id"]

        def work():
            try:
                target = trash.restore(self.d, f, t("restored_word"))
                folder = os.path.dirname(target)
                downloads.rc_call(self.d.rc_socket, "vfs/refresh", {"dir": folder} if folder else {}, timeout=30)
                activity.record(self.d, "restored", target, max(f["size"], 0))
                self.restored.emit(target, "")
            except Exception as e:
                self.restored.emit("", errors.explain(e))

        self.run(t("restoring", name=os.path.basename(f["path"])), work)

    def on_restored(self, target, error):
        self.finished()
        self.status.setText(error or t("restored_to", path=target))
        if not error:
            for i in reversed(range(self.tree.topLevelItemCount())):
                if self.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole)["id"] == self.restoring_id:
                    self.tree.takeTopLevelItem(i)
        actions.notify(self.d.name, self.status.text(), critical=bool(error))
        self.update_buttons()
