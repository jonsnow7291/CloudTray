"""The "Backups" tab: one card per backup, with what it needs next to it."""
import os
import sys
import threading

from PyQt6.QtCore import QProcess, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QCheckBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout,
                             QWidget)

from . import actions, backup, config, errors, instant, theme
from .backupdialog import BackupDialog, RecoverDialog
from .i18n import t
from .util import ago, epoch, sd_show
from .widgets import Card, ElidedLabel, Pill, dim, icon_label, icon_pixmap, styled


class BackupCard(Card):
    """One backup: its folder, the cloud it goes to, how the last run went and what can be done with it."""

    def __init__(self, view, b, cloud):
        super().__init__(hover=True)
        self.view, self.b = view, b
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(12)
        tile = QLabel()
        tile.setFixedSize(40, 40)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.setPixmap(icon_pixmap("folder", 20, theme.accent()))
        tile.setStyleSheet(f"background: {theme.rgba(theme.accent(), 0.16)}; border-radius: 10px; border: none;")
        top.addWidget(tile, 0, Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(1)
        names.addWidget(QLabel(f"<b style='font-size:11pt'>{b.name}</b>"))
        where = QHBoxLayout()
        where.setSpacing(5)
        self.path = ElidedLabel(f"{b.source.replace(config.HOME, '~')}  ·  {cloud}")
        self.path.setStyleSheet("color: palette(placeholder-text); border: none")
        where.addWidget(self.path, 1)
        if b.encrypted:
            where.addWidget(icon_label("lock", 13, theme.muted()))
            where.addWidget(dim(t("b_encrypted_tag")))
        names.addLayout(where)
        top.addLayout(names, 1)
        self.pill = Pill()
        top.addWidget(self.pill, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)
        actions_row = QHBoxLayout()
        actions_row.setSpacing(8)
        self.b_run = styled(QPushButton(t("b_now")))
        self.b_open = styled(QPushButton(t("b_recover_this" if b.encrypted else "b_open")))
        self.b_remove = styled(QPushButton(t("b_remove")), "danger")
        self.b_run.clicked.connect(lambda: view.run_now(self.b))
        self.b_open.clicked.connect(lambda: view.open_copy(self.b))
        self.b_remove.clicked.connect(lambda: view.remove(self.b))
        actions_row.addWidget(self.b_run)
        actions_row.addWidget(self.b_open)
        actions_row.addStretch(1)
        actions_row.addWidget(self.b_remove)
        lay.addLayout(actions_row)
        self.on_save = QCheckBox(t("b_instant"))
        self.on_save.toggled.connect(lambda on: view.set_on_save(self, on))
        lay.addWidget(self.on_save)

    def set_state(self, text, kind, icon, tip=""):
        self.pill.show_state(text, kind, icon)
        self.pill.setToolTip(tip)

    def set_instant(self, on):
        self.on_save.blockSignals(True)
        self.on_save.setChecked(on)
        self.on_save.blockSignals(False)


class BackupView(QWidget):
    recovered = pyqtSignal(str, str)  # target, error

    def __init__(self, drives):
        super().__init__()
        self.drives = drives
        self.mounts = [d for d in drives if d.mode == "mount"]
        self.cards = {}  # backup id -> its card
        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(QLabel(f"<b style='font-size:15pt'>{t('tab_backups')}</b>"), 1)
        self.b_add = styled(QPushButton(t("b_add")), "primary")
        self.b_add.clicked.connect(self.add)
        self.b_add.setEnabled(bool(self.mounts))
        top.addWidget(self.b_add)
        lay.addLayout(top)
        hint = dim(t("b_hint"))
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.list = QVBoxLayout()
        self.list.setSpacing(12)
        lay.addLayout(self.list)
        self.empty = Card()
        empty = QVBoxLayout(self.empty)
        empty.setContentsMargins(20, 24, 20, 24)
        empty.setSpacing(10)
        empty.addWidget(icon_label("folder", 28, theme.muted()), 0, Qt.AlignmentFlag.AlignHCenter)
        message = dim(t("b_none"))
        message.setWordWrap(True)
        message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty.addWidget(message)
        lay.addWidget(self.empty)
        lay.addStretch(1)
        self.watchers = {}  # backup id -> InstantSync, alive even while the tab is hidden
        watch = QTimer(self)
        watch.timeout.connect(self.update_watchers)
        watch.start(10_000)
        self.update_watchers()
        self.b_recover = styled(QPushButton(t("b_recover")))
        self.b_recover.clicked.connect(self.recover)
        self.b_recover.setEnabled(bool(self.mounts))
        lay.addWidget(self.b_recover)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.hide()
        lay.addWidget(self.status)
        self.recovered.connect(self.on_recovered)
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

    def set_on_save(self, card, on):
        b = card.b
        if on and instant.is_big(b.source) and QMessageBox.question(self, b.name, t("b_instant_big")) \
                != QMessageBox.StandardButton.Yes:
            card.set_instant(False)  # puts the box back as it was
            return
        instant.set_enabled(instant.BackupTarget(b), on)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def refresh(self):
        jobs = backup.load()
        for ident in [i for i in self.cards if i not in {b.id for b in jobs}]:
            gone = self.cards.pop(ident)
            gone.hide()
            self.list.removeWidget(gone)
            gone.deleteLater()
        for n, b in enumerate(jobs):
            cloud = next((d.name for d in self.drives if d.remote == b.remote), b.remote)
            card = self.cards.get(b.id)
            if card is None:  # cards are kept between refreshes, so what is under the pointer does not flicker
                card = self.cards[b.id] = BackupCard(self, b, cloud)
                self.list.insertWidget(n, card)
            card.b = b
            props = sd_show(b.unit, "ActiveState", "ExecMainExitTimestamp", "ExecMainStatus")
            when = epoch(props.get("ExecMainExitTimestamp"))
            if props.get("ActiveState") == "activating":
                card.set_state(t("in_progress"), "active", "sync")
            elif when and props.get("ExecMainStatus") == "0":
                card.set_state(ago(when), "ok", "check")
            elif when:
                card.set_state(t("last_error"), "error", "alert", ago(when))
            else:
                card.set_state(t("b_never"), "paused", "clock")
            card.set_instant(instant.enabled(instant.BackupTarget(b)))
        self.empty.setVisible(not jobs)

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

    def run_now(self, b):
        QProcess.startDetached("systemctl", ["--user", "start", "--no-block", b.unit])
        QTimer.singleShot(800, self.refresh)

    def open_copy(self, b):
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

    def remove(self, b):
        if QMessageBox.question(self, b.name, t("b_remove_q", path=b.source)) == QMessageBox.StandardButton.Yes:
            backup.remove(b)
            self.refresh()


__all__ = ["BackupView"]
