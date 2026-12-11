"""Qt tray icon and status panel."""
import hashlib
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, QRect, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QDesktopServices, QFont, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QFrame,
    QScrollArea,
    QToolButton,
    QStackedWidget,
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu,
    QMessageBox, QProgressBar, QPushButton, QSystemTrayIcon, QTabWidget, QVBoxLayout, QWidget,
)

from . import theme
from .autosplit import AutoSplit
from .backupview import BackupView
from . import errors, pause, welcome
from . import actions, activity, config, downloads, health, instant, ipc, offline, shortcuts
from .config import CACHE_DIR, RCLONE_CACHE, SYSTEMD_DIR
from .i18n import t
from .drivesettings import DriveSettingsDialog
from .errorsview import ErrorsDialog
from .settings import SettingsDialog
from .welcome import WelcomeView
from .offlineview import OfflineView
from .trashview import TrashView
from .util import (
    is_temporary,
    log_events,
    vfs_dirs,
    ago, clock, epoch, format_event, human_size, inn, last_run, read_tail,
    rclone_about, released_folders, sh, sd_show,
)

ASSETS = Path(__file__).parent / "assets"
INTERVALS = [5, 10, 15, 30, 60]


def asset_icon(name):
    p = ASSETS / name
    return QIcon(str(p)) if p.exists() else QIcon.fromTheme("folder-cloud")


def badge(name, size=30):
    """A small rounded badge with the drive's initial; neutral, no third-party logos."""
    hue = int(hashlib.md5(name.encode()).hexdigest()[:4], 16) % 360
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor.fromHsv(hue, 150, 210))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(0, 0, size, size, size * 0.25, size * 0.25)
    p.setPen(QColor("white"))
    f = QFont()
    f.setBold(True)
    f.setPixelSize(int(size * 0.55))
    p.setFont(f)
    p.drawText(QRect(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, name[:1].upper())
    p.end()
    return pm


def title_row(d, status_label):
    row = QHBoxLayout()
    logo = QLabel()
    logo.setPixmap(badge(d.name))
    row.addWidget(logo)
    row.addWidget(QLabel(f"<b style='font-size:15pt'>{d.name}</b>"))
    row.addWidget(status_label, 1)
    return row


def dim(text):
    lab = QLabel(text)
    lab.setStyleSheet("color: palette(mid)")
    return lab


def progress_bar():
    bar = QProgressBar()
    bar.setRange(0, 0)
    bar.setTextVisible(False)
    bar.setFixedHeight(6)
    bar.hide()
    return bar


def status_label():
    lab = QLabel("")
    lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return lab


class RemoveDialog(QDialog):
    def __init__(self, d, parent=None):
        super().__init__(parent)
        self.d = d
        self.setWindowTitle(t("r_title", name=d.name))
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"<b style='font-size:13pt'>{t('r_title', name=d.name)}</b>"))
        body = QLabel(t("r_body"))
        body.setWordWrap(True)
        lay.addWidget(body)
        self.local = QCheckBox(t("r_delete_local"))
        self.local_hint = self.hint(t("r_delete_local_hint", path=d.local.replace(config.HOME, "~")))
        self.local.setVisible(d.mode == "sync")
        self.local_hint.setVisible(d.mode == "sync")
        self.remote = QCheckBox(t("r_disconnect"))
        # an offline copy that stays behind would look synced and not be: delete it unless told otherwise
        self.local.setChecked(d.mode == "sync" and d.remote.endswith("/"))
        remote_hint = self.hint(t("r_disconnect_hint"))
        for widget in (self.local, self.local_hint, self.remote, remote_hint):
            lay.addWidget(widget)
        copy = d.mode == "sync" and d.remote.endswith("/")
        self.remote.setVisible(not copy)  # an offline copy shares the login of its cloud
        remote_hint.setVisible(not copy)
        self.complete = QCheckBox(t("r_complete"))
        self.complete.setVisible(not copy)
        complete_hint = self.hint(t("r_complete_hint"))
        complete_hint.setVisible(not copy)
        lay.addWidget(self.complete)
        lay.addWidget(complete_hint)

        def toggled(on):
            for box in (self.local, self.remote):
                box.setChecked(on)
                box.setEnabled(not on)

        self.complete.toggled.connect(toggled)
        buttons = QDialogButtonBox()
        ok = buttons.addButton(t("r_remove"), QDialogButtonBox.ButtonRole.AcceptRole)
        ok.setStyleSheet(f"color: {theme.danger()}")
        buttons.addButton(t("r_cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    @staticmethod
    def hint(text):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet("color: palette(mid); margin-left: 22px")
        return label

    def delete_local(self):
        # isHidden, not isVisible: this is read after the dialog has closed, when nothing is visible any more
        return not self.local.isHidden() and self.local.isChecked()

    def delete_remote(self):
        return self.remote.isChecked()

    def everything(self):
        return self.complete.isChecked()


FIRST_CLOUD = "CLOUDTRAY_FIRST_CLOUD"
REOPEN = "CLOUDTRAY_REOPEN"  # set across a reload when the panel was open
PEEK_BYTES = 256 * 1024  # same limit as the Dolphin plugin


class RemoveMixin:
    HIDDEN_EVERY = 6  # while the window is closed and idle, look every 6th tick (30 s) instead of every 5 s
    _ticks = 0

    def tick(self):
        self._ticks += 1
        if self.window().isVisible() or self.state == "active" or self._ticks % self.HIDDEN_EVERY == 0:
            self.refresh()

    """Adds a "Remove this cloud…" button to a panel."""

    def remove_row(self):
        row = QHBoxLayout()
        copy = self.d.mode == "sync" and self.d.remote.endswith("/")
        button = QPushButton(t("r_button_offline" if copy else "r_button"))
        button.setFlat(True)
        button.setStyleSheet(f"color: {theme.danger()}")
        button.clicked.connect(self.remove_cloud)
        row.addWidget(button)
        row.addStretch(1)
        if not copy:
            change = QPushButton(t("ds_button"))
            change.setFlat(True)
            change.clicked.connect(self.change_settings)
            row.addWidget(change)
        details = QPushButton(t("er_button"))
        details.setFlat(True)
        details.clicked.connect(lambda: ErrorsDialog(self.d, self).exec())
        row.addWidget(details)
        return row

    def change_settings(self):
        dialog = DriveSettingsDialog(self.d, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            changed = dialog.save()
        except (ValueError, OSError, SystemExit) as e:
            QMessageBox.warning(self, self.d.name, t("failed_with", detail=errors.explain(e)))
            return
        reload = getattr(self.window(), "on_added", None)
        if changed and reload:
            reload()

    def remove_cloud(self):
        dlg = RemoveDialog(self.d, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        args = ["-m", "cloudtray", "remove", self.d.id, "--yes"]
        args += ["--delete-local"] if dlg.delete_local() else []
        args += ["--delete-remote"] if dlg.delete_remote() else []
        args += ["--complete"] if dlg.everything() else []
        self.setEnabled(False)
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.finished.connect(lambda code, _s: self._removed(code, proc))
        proc.start(sys.executable, args)
        self._remove_proc = proc

    def _removed(self, code, proc):
        out = bytes(proc.readAll()).decode("utf-8", "replace").strip()
        if code == 0:
            restart = getattr(self.window(), "on_added", None)
            if restart:
                restart()
            return
        self.setEnabled(True)
        QMessageBox.warning(self, self.d.name, t("failed_with", detail=out.splitlines()[-1] if out else f"exit {code}"))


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


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()


def with_button(content, button):
    """`content` with a button under it, on the right."""
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(content)
    row = QHBoxLayout()
    row.addStretch(1)
    row.addWidget(button)
    lay.addLayout(row)
    return box


class Section(QWidget):
    """A title that opens and closes what is under it. Closed unless it was left open last time."""
    toggled = pyqtSignal()

    def __init__(self, key, title, body):
        super().__init__()
        self.key, self.title, self.body = key, title, body
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.head = QPushButton()
        self.head.setFlat(True)
        self.head.setCheckable(True)
        self.head.setCursor(Qt.CursorShape.PointingHandCursor)
        self.head.setStyleSheet("QPushButton { text-align: left; font-weight: bold; border: none; padding: 2px 0; }")
        lay.addWidget(self.head)
        lay.addWidget(body)
        self.head.toggled.connect(self.show_body)
        self.head.setChecked(self.saved().get(key, False))
        self.show_body(self.head.isChecked())

    @staticmethod
    def file():
        return f"{config.STATE_DIR}/sections.json"

    def saved(self):
        try:
            with open(self.file()) as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def show_body(self, on):
        self.head.setText(f"{'▾' if on else '▸'}  {self.title}")
        self.body.setVisible(on)
        data = self.saved()
        if data.get(self.key, False) != on:
            data[self.key] = on
            try:
                os.makedirs(config.STATE_DIR, exist_ok=True)
                with open(self.file(), "w") as f:
                    json.dump(data, f)
            except OSError:
                pass
        self.toggled.emit()


# ---------------------------------------------------------------- mount drive
class MountPanel(RemoveMixin, QWidget):
    cache_done = pyqtSignal(int, object)
    account_done = pyqtSignal(object)
    clear_done = pyqtSignal()
    changed = pyqtSignal()

    def __init__(self, d, tray):
        super().__init__()
        self.d, self.tray = d, tray
        self.state, self.ts = "ok", None
        self.busy = self.cache_busy = self.forgetting = False

        root = QVBoxLayout(self)
        self.status = status_label()
        root.addLayout(title_row(d, self.status))
        self.bar = progress_bar()
        root.addWidget(self.bar)
        self.transferring = []
        self.transfer_box = QWidget()
        box = QVBoxLayout(self.transfer_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(QLabel(f"<b>{t('transfers')}</b>"))
        self.transfer_rows = QVBoxLayout()
        box.addLayout(self.transfer_rows)
        self.transfer_box.hide()
        root.addWidget(self.transfer_box)

        grid = QGridLayout()
        self.v_mode = QLabel(t("on_demand", path=d.local.replace(config.HOME, "~")))
        self.v_cache, self.v_acc = QLabel("…"), QLabel("…")
        for r, (key, w) in enumerate([("mode", self.v_mode), ("downloaded", self.v_cache), ("account", self.v_acc)]):
            grid.addWidget(dim(t(key)), r, 0)
            grid.addWidget(w, r, 1)
            w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        grid.setColumnStretch(1, 1)
        root.addLayout(grid)

        self.history = QListWidget()
        self.history.setMinimumHeight(80)
        self.history.setMaximumHeight(130)
        b_history = QPushButton(t("clear_history"))
        b_history.clicked.connect(self.clear_history)
        self.sections = [Section("activity", t("activity"), with_button(self.history, b_history))]
        self.files = QListWidget()
        self.files.setMinimumHeight(100)
        self.files.setMaximumHeight(150)
        hint = QLabel(t("cache_hint"))
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(mid)")
        self.b_clear_files = QPushButton(t("free_space"))
        self.b_clear_files.clicked.connect(self.clear_cache)
        files = with_button(self.files, self.b_clear_files)
        files.layout().insertWidget(1, hint)
        self.sections.append(Section("cached_files", t("cached_files"), files))
        for section in self.sections:
            section.toggled.connect(self.changed.emit)
            root.addWidget(section)
        root.addStretch(1)  # spare height goes below the information, not between its rows

        btns = QHBoxLayout()
        self.b_restart = QPushButton(t("restart_mount"))
        b_open, b_web = QPushButton(t("open_folder")), QPushButton(t("on_web"))
        b_open.clicked.connect(self.open_folder)
        self.b_restart.clicked.connect(self.restart_mount)
        b_web.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(d.web)))
        for b in (b_open, self.b_restart, b_web):
            btns.addWidget(b)
        root.addLayout(btns)
        root.addLayout(self.remove_row())

        self.cache_done.connect(self.on_cache)
        self.account_done.connect(self.on_account)
        self.clear_done.connect(self.on_clear_done)
        self.monitor = TransferMonitor(d, self)
        self.monitor.updated.connect(self.on_transfers)
        for period, fn in ((5000, self.tick), (60_000, self.scan_cache), (300_000, self.scan_account),
                           (300_000, self.forget_shortcuts), (600_000, self.scan_owners)):
            timer = QTimer(self)
            timer.timeout.connect(fn)
            timer.start(period)
        self.refresh()
        self.scan_cache()
        self.scan_account()
        self.scan_owners()

    def forget_shortcuts(self):
        if "drive.google" in self.d.web and not self.forgetting:
            self.forgetting = True

            def work():
                try:
                    shortcuts.forget(self.d)
                finally:
                    self.forgetting = False
            threading.Thread(target=work, daemon=True).start()

    def scan_owners(self):
        if "drive.google" in self.d.web:
            threading.Thread(target=actions.scan_foreign, args=(self.d,), daemon=True).start()

    def refresh(self):
        try:
            active = sd_show(self.d.mount_unit, "ActiveState").get("ActiveState")
            if self.busy:
                self.state, text = "active", t("freeing")
            elif self.transferring and os.path.ismount(self.d.local):
                up = all(r["upload"] for r in self.transferring)
                self.state, text = "active", ("⬆ " + t("uploading")) if up else ("⬇ " + t("downloading"))
            elif active == "active" and os.path.ismount(self.d.local):
                self.state, text = "ok", "✔ " + t("mounted")
            else:
                self.state, text = "error", "⚠ " + t("unmounted")
            self.status.setText(text)
            self.show_history()
            self.bar.setVisible(self.busy)
            self.b_clear_files.setEnabled(not self.busy)
            self.b_restart.setEnabled(not self.busy)
            self.changed.emit()
        except Exception as e:
            print("refresh error:", e, file=sys.stderr, flush=True)

    def clear_history(self):
        activity.clear(self.d)
        self.show_history()

    def show_history(self):
        lines = activity.recent(self.d) or [t("no_activity")]
        if lines != [self.history.item(i).text() for i in range(self.history.count())]:
            self.history.clear()
            self.history.addItems(lines)
            self.scan_cache()  # something changed, so the list of downloaded files did too

    def summary(self):
        if self.state == "active" and self.transferring and not self.busy:
            first = self.transferring[0]
            return f"{t('tip_uploading' if first['upload'] else 'tip_downloading')} {first['name']} ({first['percentage']}%)"
        return {"ok": t("tip_mounted"), "active": t("tip_working"), "error": t("tip_unmounted")}[self.state]

    def on_transfers(self, rows):
        was_active = bool(self.transferring)
        self.transferring = rows
        clear_layout(self.transfer_rows)
        for row in rows[:5]:
            mark = "⬆ " + t("uploading") if row["upload"] else "⬇ " + t("downloading")
            self.transfer_rows.addWidget(QLabel(f"{mark} {row['name']}"))
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(max(0, min(100, row["percentage"])))
            self.transfer_rows.addWidget(bar)
            self.transfer_rows.addWidget(dim(downloads.describe(row)))
        if len(rows) > 5:
            self.transfer_rows.addWidget(dim(f"+ {len(rows) - 5}"))
        self.transfer_box.setVisible(bool(rows))
        if was_active != bool(rows):
            self.refresh()
        else:
            self.changed.emit()

    def scan_cache(self):
        if self.cache_busy:
            return
        self.cache_busy = True
        name = self.d.remote.rstrip(":")
        bases = vfs_dirs(RCLONE_CACHE, "vfsMeta", name)

        def work():
            total, items = 0, []
            for base in bases:
                for root_dir, _dirs, files in os.walk(base):
                    for f in files:
                        p = os.path.join(root_dir, f)
                        try:
                            with open(p) as fh:
                                meta = json.load(fh)
                            mtime = os.lstat(p).st_mtime
                        except (OSError, ValueError):
                            continue
                        size = int(meta.get("Size", 0))
                        have = min(size, sum(int(r.get("Size", 0)) for r in meta.get("Rs") or []))
                        data = os.path.join(base.replace("/vfsMeta/", "/vfs/"), os.path.relpath(p, base))
                        if is_temporary(os.path.relpath(p, base)) or not os.path.exists(data):  # freed: rclone may write the metadata again from memory
                            continue
                        if have < size and have <= PEEK_BYTES:
                            continue  # only the start was read, to identify the file
                        total += have
                        items.append((mtime, os.path.relpath(p, base), have, size))
            items.sort(reverse=True)
            self.cache_done.emit(total, items[:25])

        threading.Thread(target=work, daemon=True).start()

    def on_cache(self, total, items):
        self.cache_busy = False
        self.v_cache.setText(t("cache_of", used=human_size(total), limit=human_size(self.d.cache_bytes)))
        self.files.clear()
        if not items:
            self.files.addItem(t("no_cached"))
        for _m, rel, got, size in items:
            part = "" if got >= size * 0.98 else "  (" + t("partial", got=human_size(got), size=human_size(size)) + ")"
            self.files.addItem(f"{rel}   ·   {human_size(size)}{part}")

    def scan_account(self):
        threading.Thread(target=lambda: self.account_done.emit(rclone_about(self.d.remote)), daemon=True).start()

    def on_account(self, info):
        if not info:
            self.v_acc.setText(t("offline"))
            return
        text = t("used_of", used=human_size(info.get("used", 0)), total=human_size(info.get("total", 0)))
        self.v_acc.setText(f"{text}  {self.d.note}".strip())

    def sync_now(self):
        pass  # a mount is always current

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.d.local))

    def open_log(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.d.log))

    def restart_mount(self):
        sh("systemctl", "--user", "restart", self.d.mount_unit, timeout=60)
        self.refresh()

    def clear_cache(self):
        if QMessageBox.question(self, t("q_free_title"), t("q_free_body", name=self.d.name)) \
                != QMessageBox.StandardButton.Yes:
            return
        self.busy = True
        self.refresh()

        def work():
            freed, _kept = actions.evict(self.d, [])  # keeps files that are open or not uploaded yet
            activity.record(self.d, "freed", self.d.name, freed)
            self.clear_done.emit()

        threading.Thread(target=work, daemon=True).start()

    def on_clear_done(self):
        self.busy = False
        self.refresh()
        self.scan_cache()
        self.tray.showMessage(self.d.name, t("n_freed"), QSystemTrayIcon.MessageIcon.Information, 3000)


# ----------------------------------------------------------------- sync drive
class SyncPanel(RemoveMixin, QWidget):
    local_done = pyqtSignal(int, int)
    account_done = pyqtSignal(object)
    folders_done = pyqtSignal(object)
    changed = pyqtSignal()

    def __init__(self, d, tray):
        super().__init__()
        self.d, self.tray = d, tray
        self.dropin_dir = f"{SYSTEMD_DIR}/{d.timer_unit}.d"
        self.dropin = f"{self.dropin_dir}/interval.conf"
        self.sizes_file = f"{CACHE_DIR}/{d.id}-sizes.json"
        self.manual = self.op_running = self.local_busy = self.populating = False
        self.state, self.ts, self.op_proc = "ok", None, None
        self.last_exit = sd_show(d.sync_unit, "ExecMainExitTimestamp").get("ExecMainExitTimestamp")

        root = QVBoxLayout(self)
        self.status = status_label()
        root.addLayout(title_row(d, self.status))
        self.bar = progress_bar()
        root.addWidget(self.bar)

        grid = QGridLayout()
        self.v_last, self.v_next, self.v_local, self.v_acc = (QLabel("…") for _ in range(4))
        rows = [("last_sync", self.v_last), ("next_sync", self.v_next),
                ("local_folder", self.v_local), ("account", self.v_acc)]
        for r, (key, w) in enumerate(rows):
            grid.addWidget(dim(t(key)), r, 0)
            grid.addWidget(w, r, 1)
            w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        grid.setColumnStretch(1, 1)
        root.addLayout(grid)
        self.account_row = [grid.itemAtPosition(3, 0).widget(), self.v_acc]

        self.folder_title = QLabel(f"<b>{t('folders')}</b>  <span style='color:gray'>{t('folders_hint')}</span>")
        root.addWidget(self.folder_title)
        self.folder_list = QListWidget()
        self.folder_list.setMinimumHeight(130)
        self.folder_list.itemChanged.connect(self.on_folder_toggled)
        root.addWidget(self.folder_list)
        self.op_label = QLabel("")
        self.op_label.setWordWrap(True)
        root.addWidget(self.op_label)

        self.compact = False
        self.changes = QListWidget()
        self.changes.setMinimumHeight(90)
        self.changes.setMaximumHeight(120)
        self.changes_section = Section("recent_changes", t("recent_changes"), self.changes)
        self.changes_section.toggled.connect(self.changed.emit)
        root.addWidget(self.changes_section)

        row = QHBoxLayout()
        row.addWidget(QLabel(t("sync_every")))
        self.combo = QComboBox()
        for mins in INTERVALS:
            self.combo.addItem(t("hour") if mins == 60 else t("minutes", n=mins))
        self.combo.setCurrentIndex(self.interval_index())
        self.combo.activated.connect(self.set_interval)
        row.addWidget(self.combo)
        row.addStretch(1)
        root.addLayout(row)
        careful = QLabel(t("sync_delete_hint"))
        careful.setStyleSheet("color: #e67e22")
        careful.setWordWrap(True)
        root.addWidget(careful)
        on_save = QCheckBox(t("instant"))
        on_save.setChecked(instant.enabled(d))
        on_save.toggled.connect(lambda on: instant.set_enabled(d, on))
        root.addWidget(on_save)
        self.instant = instant.InstantSync(d, self)
        self.delete_warning = instant.DeleteWarning(d, tray, self)

        btns = QHBoxLayout()
        self.b_sync, self.b_pause = QPushButton(t("sync_now")), QPushButton(t("pause"))
        b_open, b_web = QPushButton(t("open_folder")), QPushButton(t("on_web"))
        self.b_sync.clicked.connect(self.sync_now)
        self.b_pause.clicked.connect(self.toggle_pause)
        b_open.clicked.connect(self.open_folder)
        b_web.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(d.web)))
        for b in (self.b_sync, self.b_pause, b_open, b_web):
            btns.addWidget(b)
        root.addLayout(btns)
        root.addLayout(self.remove_row())

        self.local_done.connect(self.on_local)
        self.account_done.connect(self.on_account)
        self.folders_done.connect(self.on_folders)
        for period, fn in ((5000, self.tick), (60_000, self.scan_local),
                           (300_000, self.scan_account), (3_600_000, self.load_folders)):
            timer = QTimer(self)
            timer.timeout.connect(fn)
            timer.start(period)
        self.refresh()
        self.scan_local()
        self.scan_account()
        self.load_folders()

    def set_compact(self):
        """Used under the offline tree, which already shows the contents."""
        self.compact = True
        for widget in (self.folder_title, self.folder_list, self.op_label, self.changes_section,
                       *self.account_row):
            widget.hide()

    # ---- folders ----
    def load_folders(self):
        if self.op_running:
            return

        def work():
            try:
                with open(self.sizes_file) as f:
                    sizes = json.load(f).get("sizes", {})
            except Exception:
                sizes = {}
            r = sh("rclone", "lsjson", self.d.remote, "--dirs-only", timeout=120)
            try:
                names = sorted(e["Name"] for e in json.loads(r.stdout))
            except Exception:
                names = sorted(sizes)
            self.folders_done.emit({n: sizes.get(n) for n in names})
            fresh = os.path.exists(self.sizes_file) and time.time() - os.path.getmtime(self.sizes_file) < 21600
            changed = False
            for n in names:
                if n in sizes and fresh:
                    continue
                rs = sh("rclone", "size", f"{self.d.remote}{n}", "--json", timeout=300)
                try:
                    sizes[n] = json.loads(rs.stdout)["bytes"]
                    changed = True
                except Exception:
                    pass
            if changed:
                os.makedirs(CACHE_DIR, exist_ok=True)
                with open(self.sizes_file, "w") as f:
                    json.dump({"sizes": sizes}, f)
                self.folders_done.emit({n: sizes.get(n) for n in names})

        threading.Thread(target=work, daemon=True).start()

    def on_folders(self, data):
        released = released_folders(self.d.filters)
        self.populating = True
        self.folder_list.clear()
        for name, size in data.items():
            it = QListWidgetItem(f"{name}      {human_size(size) if size is not None else '…'}")
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Unchecked if name in released else Qt.CheckState.Checked)
            it.setData(Qt.ItemDataRole.UserRole, name)
            it.setData(Qt.ItemDataRole.UserRole + 1, size or 0)
            self.folder_list.addItem(it)
        self.populating = False
        self.folder_title.setVisible(bool(data) and not self.compact)  # a folder without subfolders has nothing to choose
        self.folder_list.setVisible(bool(data) and not self.compact)
        self.changes.setMaximumHeight(120 if data else 16_777_215)  # take the room the folders leave

    def on_folder_toggled(self, item):
        if self.populating or self.op_running:
            return
        name = item.data(Qt.ItemDataRole.UserRole)
        size = human_size(item.data(Qt.ItemDataRole.UserRole + 1) or 0)
        keep = item.checkState() == Qt.CheckState.Checked
        msg = t("q_keep", folder=name, size=size) if keep else t("q_release", folder=name, size=size)
        if QMessageBox.question(self, self.d.name, msg) != QMessageBox.StandardButton.Yes:
            self.populating = True
            item.setCheckState(Qt.CheckState.Unchecked if keep else Qt.CheckState.Checked)
            self.populating = False
            return
        self.run_folder_op("keep" if keep else "release", name)

    def run_folder_op(self, action, name):
        self.op_running = True
        self.folder_list.setEnabled(False)
        self.bar.show()
        self.op_label.setText(t("starting"))
        p = QProcess(self)
        p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)

        def on_out():
            lines = bytes(p.readAll()).decode("utf-8", "replace").strip().splitlines()
            if lines:
                self.op_label.setText(lines[-1][:200])

        def on_done(code, _status):
            self.op_running = False
            self.folder_list.setEnabled(True)
            ok = code == 0
            text = self.op_label.text()
            self.tray.showMessage(self.d.name, text if ok else t("failed_with", detail=text),
                                  QSystemTrayIcon.MessageIcon.Information if ok else QSystemTrayIcon.MessageIcon.Critical,
                                  8000)
            self.load_folders()
            self.scan_local()
            self.refresh()

        p.readyReadStandardOutput.connect(on_out)
        p.finished.connect(on_done)
        p.start(sys.executable, ["-m", "cloudtray", "folder", self.d.id, action, name])
        self.op_proc = p

    # ---- state ----
    def is_paused(self):
        return sh("systemctl", "--user", "is-active", self.d.timer_unit).stdout.strip() != "active"

    def next_run(self):
        try:
            data = json.loads(sh("systemctl", "--user", "list-timers", self.d.timer_unit, "--all", "-o", "json").stdout or "[]")
            nxt = data[0].get("next") if data else None
            return nxt // 1_000_000 if nxt else None
        except Exception:
            return None

    def summary(self):
        key = {"active": "tip_syncing", "error": "tip_error", "paused": "tip_paused"}.get(self.state)
        if key:
            return t(key)
        return t("tip_ok") + (f" ({ago(self.ts)})" if self.ts else "")

    def refresh(self):
        try:
            props = sd_show(self.d.sync_unit, "ActiveState", "ExecMainExitTimestamp", "ExecMainStatus")
            active = self.op_running or props.get("ActiveState") in ("activating", "active")
            ts = epoch(props.get("ExecMainExitTimestamp"))
            failed = props.get("ExecMainStatus", "0") not in ("0", "")
            paused = self.is_paused()
            if not active and props.get("ExecMainExitTimestamp") != self.last_exit:
                self.last_exit = props.get("ExecMainExitTimestamp")
                self.on_run_finished(not failed)

            if active:
                self.state, text = "active", "🔄 " + (t("working") if self.op_running else t("syncing"))
            elif failed:
                self.state, text = "error", "⚠ " + t("last_error")
                self.status.setToolTip(errors.last_problem(self.d.log))
            elif paused:
                self.state, text = "paused", "⏸ " + t("paused")
            else:
                self.state, text = "ok", "✔ " + t("up_to_date")
            self.status.setText(text)
            self.bar.setVisible(active)
            self.ts = ts

            mark = "✘" if failed else "✔"
            self.v_last.setText(f"{clock(ts)}  ({ago(ts)})  {mark}" if ts else "—")
            if active:
                self.v_next.setText(t("in_progress"))
            elif paused:
                self.v_next.setText(t("paused_next"))
            else:
                nxt = self.next_run()
                self.v_next.setText(f"{clock(nxt)}  ({inn(nxt)})" if nxt else "—")
            self.b_pause.setText(t("resume") if paused else t("pause"))
            self.b_sync.setEnabled(not active)

            self.changes.clear()
            events = [e for e in log_events(self.d.log) if offline.MARKER not in e[3]]
            for hhmm, kind, direction, name in events:
                self.changes.addItem(f"{hhmm}   {format_event(kind, direction, name)}")
            if not events:
                self.changes.addItem(t("no_changes"))
            self.changed.emit()
        except Exception as e:
            print("refresh error:", e, file=sys.stderr, flush=True)

    def on_run_finished(self, ok):
        lines = last_run(read_tail(self.d.log))
        text = "\n".join(lines)
        manual, self.manual = self.manual, False
        warn = QSystemTrayIcon.MessageIcon
        if not ok:
            if "too many deletes" in text.lower():
                self.tray.showMessage(t("n_mass_title", name=self.d.name), t("n_mass_body", pct=self.d.max_delete),
                                      warn.Critical, 15000)
            else:
                self.tray.showMessage(t("n_fail_title", name=self.d.name), errors.last_problem(self.d.log) or t("n_fail_body"),
                                      warn.Critical, 10000)
            return
        if any(re.search(r"\.conflict\d+", line) for line in lines):
            self.tray.showMessage(t("n_conflict_title", name=self.d.name), t("n_conflict_body"), warn.Warning, 10000)
        elif manual:
            self.tray.showMessage(self.d.name, t("n_done"), warn.Information, 3000)
        self.scan_local()

    def scan_local(self):
        if self.local_busy:
            return
        self.local_busy = True

        def work():
            total = n = 0
            for root_dir, _dirs, files in os.walk(self.d.local):
                for f in files:
                    try:
                        total += os.lstat(os.path.join(root_dir, f)).st_size
                        n += 1
                    except OSError:
                        pass
            self.local_done.emit(total, n)

        threading.Thread(target=work, daemon=True).start()

    def on_local(self, total, n):
        self.local_busy = False
        self.v_local.setText(f"{human_size(total)}  ·  {t('files', n=n)}")

    def scan_account(self):
        threading.Thread(target=lambda: self.account_done.emit(rclone_about(self.d.remote)), daemon=True).start()

    def on_account(self, info):
        if not info:
            self.v_acc.setText(t("offline"))
            return
        text = t("used_of", used=human_size(info.get("used", 0)), total=human_size(info.get("total", 0)))
        self.v_acc.setText(f"{text}  {self.d.note}".strip())

    # ---- actions ----
    def sync_now(self):
        if self.op_running or sd_show(self.d.sync_unit, "ActiveState").get("ActiveState") in ("activating", "active"):
            return
        self.manual = True
        self.tray.showMessage(self.d.name, t("syncing"), QSystemTrayIcon.MessageIcon.Information, 1500)
        QProcess.startDetached("systemctl", ["--user", "start", "--no-block", self.d.sync_unit])
        QTimer.singleShot(800, self.refresh)

    def toggle_pause(self):
        sh("systemctl", "--user", "start" if self.is_paused() else "stop", self.d.timer_unit)
        self.refresh()

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.d.local))

    def open_log(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.d.log))

    def interval_index(self):
        try:
            with open(self.dropin) as f:
                m = re.search(r"OnUnitInactiveSec=(\d+)min", f.read())
            mins = int(m.group(1)) if m else self.d.interval
        except OSError:
            mins = self.d.interval
        return INTERVALS.index(mins) if mins in INTERVALS else 1

    def set_interval(self, idx):
        os.makedirs(self.dropin_dir, exist_ok=True)
        with open(self.dropin, "w") as f:
            f.write(f"[Timer]\nOnUnitInactiveSec=\nOnUnitInactiveSec={INTERVALS[idx]}min\n")
        sh("systemctl", "--user", "daemon-reload")
        if not self.is_paused():
            sh("systemctl", "--user", "restart", self.d.timer_unit)
        self.refresh()


class ProblemBanner(QWidget):
    """Red box on top of a panel while a drive needs attention, with a button to log in again."""

    def __init__(self, panel):
        super().__init__()
        self.panel, self.d, self.process = panel, panel.d, None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setStyleSheet("background: #b3261e; color: white; padding: 8px; border-radius: 6px")
        self.button = QPushButton(t("reconnect"))
        self.button.clicked.connect(self.reconnect)
        lay.addWidget(self.text)
        lay.addWidget(self.button)
        more = QPushButton(t("er_see"))
        more.setFlat(True)
        more.clicked.connect(lambda: ErrorsDialog(self.d, self).exec())
        lay.addWidget(more)
        self.hide()

    def check(self):
        try:
            problem, notify, last_ok = health.check(self.d)
        except Exception as e:
            print("health error:", e, file=sys.stderr, flush=True)
            return
        self.panel.problem = problem
        if problem:
            key = "p_auth" if problem == "auth" else "p_stalled"
            message = t(key, name=self.d.name, since=ago(int(last_ok)))
            reason = errors.last_problem(self.d.log) if problem == "stalled" else ""
            if reason:
                message += " " + reason
            fixable = problem == "auth" and health.can_reconnect(self.d)
            if problem == "auth" and not fixable:
                message += " " + t("p_manual", remote=self.d.base_remote)
            self.text.setText(message)
            self.button.setVisible(fixable)
            if notify:
                actions.notify(self.d.name, message, critical=True)
        self.setVisible(bool(problem))
        self.panel.changed.emit()

    def reconnect(self):
        self.button.setEnabled(False)
        self.text.setText(t("p_browser"))
        self.process = p = QProcess(self)

        def done(code, _status):
            self.button.setEnabled(True)
            if code == 0:
                unit = self.d.mount_unit if self.d.mode == "mount" else self.d.sync_unit
                sh("systemctl", "--user", "reset-failed", unit)
                QProcess.startDetached("systemctl", ["--user", "restart", "--no-block", unit])
                self.text.setText(t("p_reconnected"))
                QTimer.singleShot(8000, self.check)
            else:
                self.text.setText(t("p_reconnect_failed", remote=self.d.base_remote))

        p.finished.connect(done)
        p.start("rclone", ["config", "reconnect", self.d.base_remote, "--auto-confirm"])
        QTimer.singleShot(300_000, p.kill)  # the browser login was abandoned


class Switcher(QWidget):
    """Equal-width buttons that choose which page is shown (a segmented control)."""

    STYLE = """
        QPushButton[segment="true"] { padding: 7px; border: 1px solid palette(mid); background: palette(button); }
        QPushButton[segment="true"]:checked { background: palette(highlight); color: palette(highlighted-text);
                              border-color: palette(highlight); font-weight: bold; }
        QPushButton[segment="true"]#first { border-top-left-radius: 6px; border-bottom-left-radius: 6px; }
        QPushButton[segment="true"]#last { border-top-right-radius: 6px; border-bottom-right-radius: 6px; }
    """

    def __init__(self, pages):
        super().__init__()
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        row.setSpacing(0)
        self.stack = QStackedWidget()
        self.buttons = []
        for i, (label, page) in enumerate(pages):
            button = QPushButton(label)
            button.setProperty("segment", True)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setObjectName("first" if i == 0 else "last" if i == len(pages) - 1 else "middle")
            button.clicked.connect(lambda _checked, n=i: self.setCurrentIndex(n))
            row.addWidget(button, 1)
            self.buttons.append(button)
            self.stack.addWidget(page)
        self.setStyleSheet(self.STYLE)
        lay.addLayout(row)
        lay.addWidget(self.stack)
        self.setCurrentIndex(0)

    def setCurrentIndex(self, i):
        self.buttons[i].setChecked(True)
        self.stack.setCurrentIndex(i)


def scrollable(page):
    """Wrap a page so a small screen can scroll it instead of cutting it off."""
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(page)
    area.setMinimumWidth(page.minimumSizeHint().width() + area.verticalScrollBar().sizeHint().width())
    return area


# --------------------------------------------------------------------- window
class Window(QWidget):
    def __init__(self, drives, tray, on_added=None):
        super().__init__()
        self.tray, self.on_added = tray, on_added
        self.setWindowTitle("CloudTray")
        self.setWindowIcon(asset_icon("cloudtray.svg"))
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        self.panels = []
        self.tabs = None
        if drives:
            self.tabs = QTabWidget()
            lay.addWidget(self.tabs)
            for d in drives:
                panel = (MountPanel if d.mode == "mount" else SyncPanel)(d, tray)
                panel.problem = None
                panel.changed.connect(self.update_tray)
                for section in panel.findChildren(Section):  # the window follows what is opened or closed
                    section.toggled.connect(lambda: QTimer.singleShot(0, self.fit_screen))
                self.panels.append(panel)
                banner = ProblemBanner(panel)
                panel.layout().insertWidget(1, banner)
                timer = QTimer(banner)
                timer.timeout.connect(banner.check)
                timer.start(60_000)
                QTimer.singleShot(5000, banner.check)
            self.tabs.setCornerWidget(self.gear_button(), Qt.Corner.TopRightCorner)
            self.add_tabs(drives)
            self.tabs.addTab(scrollable(BackupView(drives)), QIcon.fromTheme("document-save"), t("tab_backups"))
        else:
            self.setMinimumHeight(420)
            top = QHBoxLayout()
            top.addStretch(1)
            top.addWidget(self.gear_button())  # the language can be chosen from the very start
            lay.addLayout(top)
            lay.addWidget(WelcomeView(self.add_cloud))
        if drives:
            row = QHBoxLayout()
            row.addStretch(1)
            add = QPushButton(t("add_cloud"))
            add.clicked.connect(self.add_cloud)
            row.addWidget(add)
            lay.addLayout(row)
        self.update_tray()

    def gear_button(self):
        gear = QToolButton()
        gear.setIcon(QIcon.fromTheme("configure", asset_icon("gear.svg")))
        gear.setToolTip(t("settings"))
        gear.setAutoRaise(True)
        gear.clicked.connect(self.open_settings)
        return gear

    def open_settings(self):
        dialog = SettingsDialog(self)
        if dialog.exec() == SettingsDialog.DialogCode.Accepted and dialog.apply() and self.on_added:
            self.on_added()  # reload with the new texts

    def add_cloud(self):
        from .wizard import SetupWizard
        wiz = SetupWizard(self)
        first = not self.panels
        if wiz.exec() == SetupWizard.DialogCode.Accepted and self.on_added:
            if first:
                os.environ[FIRST_CLOUD] = "1"  # explain the next steps once the panel reloads
            self.on_added()

    def add_tabs(self, drives):
        """One tab per cloud. Offline folders go inside their cloud, in a second sub-tab."""
        self.places = {}  # drive id -> function that brings its panel to the front
        copies = {}
        for panel in self.panels:
            parent = offline.parent_of(panel.d, drives)
            if parent:
                copies.setdefault(parent.id, []).append(panel)
        for panel in self.panels:
            if offline.parent_of(panel.d, drives):
                continue
            page, inner, view = panel, None, None
            mine = copies.get(panel.d.id, [])
            views = []
            if mine:
                for copy in mine:
                    copy.set_compact()
                view = OfflineView(mine, panel.d)
                views.append((t("tab_offline", n=len(mine)), view))
            if panel.d.mode == "mount" and "drive.google" in panel.d.web:
                views.append((t("tab_trash"), TrashView(panel.d)))
            if views:
                page = inner = Switcher([(t("tab_on_demand"), panel), *views])
            index = self.tabs.addTab(scrollable(page), QIcon(badge(panel.d.name, 18)), panel.d.name)
            self.places[panel.d.id] = lambda i=index, w=inner: (self.tabs.setCurrentIndex(i),
                                                                w and w.setCurrentIndex(0))
            for n, copy in enumerate(mine):
                self.places[copy.d.id] = lambda i=index, w=inner, n=n, v=view: (
                    self.tabs.setCurrentIndex(i), w.setCurrentIndex(1), v.show_copy(n))

    def page(self):
        page = self.tabs.currentWidget()
        return page.widget() if isinstance(page, QScrollArea) else page

    def fit_screen(self):
        """As tall as the content needs, but never taller than the screen."""
        screen = self.screen()
        if screen is None or not self.tabs:
            return
        wanted = max((self.tabs.widget(i).widget().sizeHint().height() for i in range(self.tabs.count())
                      if isinstance(self.tabs.widget(i), QScrollArea)), default=500)
        room = screen.availableGeometry().height() - 60
        self.resize(max(self.width(), self.minimumSizeHint().width()), min(wanted + 110, room))

    def place(self):
        """Which tab and view are open, as "tab:view", to come back to them after a reload."""
        if not self.tabs:
            return "0:0"
        page = Window.page(self)
        view = page.stack.currentIndex() if isinstance(page, Switcher) else 0
        return f"{self.tabs.currentIndex()}:{view}"

    def go_to(self, place):
        try:
            tab, view = (int(n) for n in place.split(":"))
        except ValueError:
            return
        if not self.tabs or not 0 <= tab < self.tabs.count():
            return
        self.tabs.setCurrentIndex(tab)
        page = Window.page(self)
        if isinstance(page, Switcher) and 0 <= view < len(page.buttons):  # the view may be gone
            page.setCurrentIndex(view)

    def focus_drive(self, ident):
        if self.tabs and ident in self.places:
            self.places[ident]()

    def update_tray(self):
        states = [p.state for p in self.panels]
        if any(p.problem for p in self.panels):
            self.tray.setIcon(QIcon.fromTheme("dialog-error", asset_icon("cloudtray-symbolic.svg")))
        elif "active" in states:
            self.tray.setIcon(QIcon.fromTheme("emblem-synchronizing", asset_icon("cloudtray-symbolic.svg")))
        elif "error" in states:
            self.tray.setIcon(QIcon.fromTheme("dialog-warning", asset_icon("cloudtray-symbolic.svg")))
        elif states and all(s == "paused" for s in states):
            self.tray.setIcon(QIcon.fromTheme("media-playback-pause", asset_icon("cloudtray-symbolic.svg")))
        else:
            self.tray.setIcon(asset_icon("cloudtray-symbolic.svg"))
        self.tray.setToolTip("\n".join(f"{p.d.name}: {t('tip_attention') if p.problem else p.summary()}" for p in self.panels) or "CloudTray")

    def closeEvent(self, ev):
        ev.ignore()
        self.hide()


def main():
    if ipc.send("show"):
        return 0  # already running: it brings its window to the front
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("CloudTray")
    app.setDesktopFileName("cloudtray")
    app.setWindowIcon(asset_icon("cloudtray.svg"))
    try:
        from . import integration
        integration.write_overlay_map(config.load())
    except OSError:
        pass
    listener = ipc.Listener()
    tray = QSystemTrayIcon(asset_icon("cloudtray-symbolic.svg"))

    def restart():
        if win.isVisible():  # adding or removing a cloud must not make the panel vanish
            os.environ[REOPEN] = win.place()
        listener.server.close()
        tray.hide()
        os.execv(sys.executable, [sys.executable, "-m", "cloudtray"])

    win = Window(config.load(), tray, on_added=restart)
    drives = config.load()
    AutoSplit([(m.local, m.local + "-offline") for m in drives
               if any(offline.parent_of(c, drives) is m for c in drives)], parent=win)

    def show(ident=None):
        for p in win.panels:
            p.refresh()
            for fn in ("scan_local", "scan_cache"):
                if hasattr(p, fn):
                    getattr(p, fn)()
        if ident:
            win.focus_drive(ident)
        if not win.isVisible():
            win.fit_screen()
        win.show()
        win.raise_()
        win.activateWindow()

    listener.received.connect(lambda msg: restart() if msg == "reload"
                              else show(msg.split(":", 1)[1] if msg.startswith("show:") else None))

    menu = QMenu()
    entries = [(t("show_panel"), lambda: show()), (t("sync_all"), lambda: [p.sync_now() for p in win.panels]),
               (t("add_cloud"), lambda: (show(), win.add_cloud()))]
    for label, fn in entries:
        a = QAction(label)
        a.triggered.connect(fn)
        menu.addAction(a)
    pausing = QAction(t("pause_all"))
    pausing.setCheckable(True)
    pausing.setChecked(pause.is_paused())

    def set_paused(on):
        (pause.pause_all if on else pause.resume_all)()
        for panel in win.panels:
            panel.refresh()

    pausing.toggled.connect(set_paused)
    menu.addAction(pausing)
    if pause.is_paused():
        pause.pause_all()  # after a restart the timers come back on their own: keep them paused
    menu.addSeparator()
    for p in win.panels:
        a = QAction(t("open_named", name=p.d.name))
        a.triggered.connect(p.open_folder)
        menu.addAction(a)
    menu.addSeparator()
    for p in win.panels:
        a = QAction(t("log_named", name=p.d.name))
        a.triggered.connect(p.open_log)
        menu.addAction(a)
    menu.addSeparator()
    quit_action = QAction(t("quit"))
    quit_action.triggered.connect(app.quit)
    menu.addAction(quit_action)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: (win.hide() if win.isVisible() else show())
        if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
    tray.show()
    place = os.environ.pop(REOPEN, None)
    if place:
        show()
        win.go_to(place)
    elif welcome.first_launch_pending():
        show()  # right after installing, an icon next to the clock alone looks like nothing happened
    if os.environ.pop(FIRST_CLOUD, None) and win.panels:
        show()
        welcome.next_steps(win.panels[0].d, win)
    return app.exec()
