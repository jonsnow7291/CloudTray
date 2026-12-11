"""The "Backups" tab."""
import os
import sys
import threading

from PyQt6.QtCore import QProcess, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QIcon
from PyQt6.QtWidgets import (QCheckBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QTreeWidget,
                             QTreeWidgetItem, QVBoxLayout, QWidget)

from . import actions, backup, config, errors, instant
from .backupdialog import BackupDialog, RecoverDialog
from .i18n import t
from .util import ago, epoch, sd_show
from .widgets import icon


class BackupView(QWidget):
    recovered = pyqtSignal(str, str)  # target, error

    def __init__(self, drives):
        super().__init__()
        self.drives = drives
        self.mounts = [d for d in drives if d.mode == "mount"]
        lay = QVBoxLayout(self)
        hint = QLabel(t("b_hint"))
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setHeaderLabels([t("col_folder"), t("col_cloud"), t("last_sync")])
        self.tree.setColumnWidth(0, 220)
        self.tree.itemSelectionChanged.connect(self.update_buttons)
        lay.addWidget(self.tree, 1)
        self.watchers = {}  # backup id -> InstantSync, alive even while the tab is hidden
        self.on_save = QCheckBox(t("b_instant"))
        self.on_save.toggled.connect(self.set_on_save)
        lay.addWidget(self.on_save)
        watch = QTimer(self)
        watch.timeout.connect(self.update_watchers)
        watch.start(10_000)
        self.update_watchers()
        row = QHBoxLayout()
        self.b_add = QPushButton(t("b_add"))
        self.b_run, self.b_open = QPushButton(t("b_now")), QPushButton(t("b_open"))
        self.b_remove = QPushButton(t("b_remove"))
        self.b_add.clicked.connect(self.add)
        self.b_run.clicked.connect(self.run_now)
        self.b_open.clicked.connect(self.open_copy)
        self.b_remove.clicked.connect(self.remove)
        for b in (self.b_add, self.b_run, self.b_open, self.b_remove):
            row.addWidget(b)
        lay.addLayout(row)
        self.b_recover = QPushButton(t("b_recover"))
        self.b_recover.clicked.connect(self.recover)
        self.b_recover.setEnabled(bool(self.mounts))
        lay.addWidget(self.b_recover)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.hide()
        lay.addWidget(self.status)
        self.recovered.connect(self.on_recovered)
        self.b_add.setEnabled(bool(self.mounts))
        timer = QTimer(self)
        timer.timeout.connect(lambda: self.isVisible() and self.refresh())
        timer.start(5000)
        self.refresh()

    def update_watchers(self):
        jobs = {b.id: b for b in backup.load()}
        for ident in [i for i in self.watchers if i not in jobs]:
            watcher = self.watchers.pop(ident)
            watcher.timer.stop()
            if watcher.watcher:
                watcher.stop()
            watcher.deleteLater()
        for ident, b in jobs.items():
            if ident not in self.watchers:
                self.watchers[ident] = instant.InstantSync(instant.BackupTarget(b), self, quiet=60, gap=300,
                                                           skip=instant.SKIP_IN_BACKUPS)

    def set_on_save(self, on):
        if self.selected() is None:
            return
        b = backup.find(self.selected())
        if on and instant.is_big(b.source) and QMessageBox.question(self, b.name, t("b_instant_big")) \
                != QMessageBox.StandardButton.Yes:
            self.update_buttons()  # puts the box back as it was
            return
        instant.set_enabled(instant.BackupTarget(b), on)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def selected(self):
        chosen = self.tree.selectedItems()
        return chosen[0].data(0, Qt.ItemDataRole.UserRole) if chosen else None

    def refresh(self):
        current = self.selected()
        self.tree.clear()
        for b in backup.load():
            props = sd_show(b.unit, "ActiveState", "ExecMainExitTimestamp", "ExecMainStatus")
            when = epoch(props.get("ExecMainExitTimestamp"))
            if props.get("ActiveState") == "activating":
                state, mark = t("in_progress"), "sync"
            elif when:
                state, mark = ago(when), "check" if props.get("ExecMainStatus") == "0" else "alert"
            else:
                state, mark = "—", None
            cloud = next((d.name for d in self.drives if d.remote == b.remote), b.remote)
            item = QTreeWidgetItem(self.tree, [b.source.replace(config.HOME, "~"), cloud, state])
            item.setIcon(0, QIcon.fromTheme("folder"))
            if b.encrypted:
                item.setIcon(1, icon("lock"))
            if mark:
                item.setIcon(2, icon(mark))
            item.setData(0, Qt.ItemDataRole.UserRole, b.id)
            if b.id == current:
                item.setSelected(True)
        self.update_buttons()

    def update_buttons(self):
        for button in (self.b_run, self.b_open, self.b_remove, self.on_save):
            button.setEnabled(self.selected() is not None)
        on = self.selected() is not None and instant.enabled(instant.BackupTarget(backup.find(self.selected())))
        encrypted = self.selected() is not None and backup.find(self.selected()).encrypted
        self.b_open.setText(t("b_recover_this" if encrypted else "b_open"))
        self.on_save.blockSignals(True)
        self.on_save.setChecked(on)
        self.on_save.blockSignals(False)

    def add(self):
        source = QFileDialog.getExistingDirectory(self, t("b_add"), config.HOME)
        if not source:
            return
        chosen = BackupDialog.ask(source, self.mounts, self)
        if chosen is None:
            return
        mount, folder, password = chosen
        try:
            b = backup.add(source, mount.remote, self.drives, folder=folder, password=password)
        except backup.BackupError as e:
            QMessageBox.warning(self, mount.name, str(e))
            return
        QProcess.startDetached("systemctl", ["--user", "start", "--no-block", b.unit])
        QTimer.singleShot(800, self.refresh)

    def run_now(self):
        b = backup.find(self.selected())
        QProcess.startDetached("systemctl", ["--user", "start", "--no-block", b.unit])
        QTimer.singleShot(800, self.refresh)

    def open_copy(self):
        b = backup.find(self.selected())
        if b.encrypted:
            self.restore(b)  # the cloud folder only holds scrambled names: recover to a folder instead
            return
        mount = next((d for d in self.mounts if d.remote == b.remote), None)
        if not mount:
            return
        folder = os.path.join(mount.local, b.destination[len(b.remote):])
        if os.path.isdir(folder):
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))
        else:
            QMessageBox.information(self, mount.name, t("b_not_yet"))

    def restore(self, b):
        target = QFileDialog.getExistingDirectory(self, t("b_restore_to"), config.HOME)
        if not target:
            return
        process = QProcess(self)
        process.finished.connect(lambda code, _s: QMessageBox.information(
            self, b.name, t("b_restored" if code == 0 else "b_restore_failed", path=target)))
        process.start(sys.executable, ["-m", "cloudtray", "backup", "restore", b.id, "--to", target])

    def recover(self):
        dialog = RecoverDialog(self.mounts, self)
        if dialog.exec() != RecoverDialog.DialogCode.Accepted:
            return
        source, password, target = dialog.cloud_path(), dialog.password.text(), dialog.target.text()
        flags = dialog.mount().rclone_flags
        self.b_recover.setEnabled(False)
        self.status.setText(t("b_recovering"))
        self.status.show()

        def work():
            try:
                backup.recover(source, password, target, flags)
                self.recovered.emit(target, "")
            except Exception as e:
                self.recovered.emit(target, errors.explain(e))

        threading.Thread(target=work, daemon=True).start()

    def on_recovered(self, target, error):
        self.b_recover.setEnabled(True)
        self.status.setText(error or t("b_restored", path=target))
        actions.notify("CloudTray", self.status.text(), critical=bool(error))

    def remove(self):
        b = backup.find(self.selected())
        if QMessageBox.question(self, b.name, t("b_remove_q", path=b.source)) == QMessageBox.StandardButton.Yes:
            backup.remove(b)
            self.refresh()


__all__ = ["BackupView"]
