"""Panel of a drive that is mounted on demand."""
import json
import os
import sys
import threading

from PyQt6.QtCore import pyqtSignal, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from . import actions, activity, config, downloads, filetypes, shortcuts, theme
from .config import RCLONE_CACHE
from .i18n import t
from .util import ago, human_size, is_temporary, rclone_about, sd_show, sh, vfs_dirs
from .removeui import RemoveMixin
from .transfers import TransferMonitor
from .widgets import Card, clear_layout, dim, icon_label, progress_bar, Row, RowList, Section, StatTile, status_label, styled, title_row


PEEK_BYTES = 256 * 1024  # same limit as the Dolphin plugin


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
        root.setSpacing(12)
        self.status = status_label()
        root.addLayout(title_row(d, self.status, t("on_demand", path=d.local.replace(config.HOME, "~"))))
        self.bar = progress_bar()
        root.addWidget(self.bar)
        self.transferring = []
        self.transfer_box = Card()
        box = QVBoxLayout(self.transfer_box)
        box.setContentsMargins(12, 10, 12, 10)
        box.addWidget(QLabel(f"<b>{t('transfers')}</b>"))
        self.transfer_rows = QVBoxLayout()
        box.addLayout(self.transfer_rows)
        self.transfer_box.hide()
        root.addWidget(self.transfer_box)

        tiles = QHBoxLayout()
        tiles.setSpacing(12)
        self.t_cache, self.t_acc = StatTile(t("downloaded")), StatTile(t("account"))
        tiles.addWidget(self.t_cache)
        tiles.addWidget(self.t_acc)
        root.addLayout(tiles)

        self.history = RowList(170)
        b_history = styled(QPushButton(t("clear_history")), "link")
        b_history.clicked.connect(self.clear_history)
        self.s_history = Section("activity", t("activity"), self.history, [b_history, self.errors_button()])
        self.files = RowList(190)
        hint = dim(t("cache_hint"))
        hint.setWordWrap(True)
        hint.setContentsMargins(12, 6, 12, 10)
        cached = QWidget()
        cached_lay = QVBoxLayout(cached)
        cached_lay.setContentsMargins(0, 0, 0, 0)
        cached_lay.setSpacing(0)
        cached_lay.addWidget(self.files)
        cached_lay.addWidget(hint)
        self.b_clear_files = styled(QPushButton(t("free_space")), "link")
        self.b_clear_files.clicked.connect(self.clear_cache)
        self.s_files = Section("cached_files", t("cached_files"), cached, self.b_clear_files)
        self.sections = [self.s_history, self.s_files]
        for section in self.sections:
            section.toggled.connect(self.changed.emit)
            root.addWidget(section)
        self.history_key = None

        btns = QHBoxLayout()
        self.b_restart = styled(QPushButton(t("restart_mount")))
        b_open, b_web = styled(QPushButton(t("open_folder")), "primary"), styled(QPushButton(t("on_web")))
        b_open.clicked.connect(self.open_folder)
        self.b_restart.clicked.connect(self.restart_mount)
        b_web.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(d.web)))
        for b in (b_open, self.b_restart, b_web):
            btns.addWidget(b)
        root.addLayout(btns)
        root.addStretch(1)  # spare height goes below the buttons, so closed lists leave no gap above them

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
            icon = None
            if self.busy:
                self.state, text = "active", t("freeing")
            elif self.transferring and os.path.ismount(self.d.local):
                up = all(r["upload"] for r in self.transferring)
                self.state, text, icon = "active", t("uploading" if up else "downloading"), "arrow-up" if up else "arrow-down"
            elif active == "active" and os.path.ismount(self.d.local):
                self.state, text = "ok", t("mounted")
            else:
                self.state, text = "error", t("unmounted")
            self.status.show_state(text, self.state, icon)
            self.show_history()
            self.bar.setVisible(self.busy)
            self.b_clear_files.setEnabled(not self.busy)
            self.b_restart.setEnabled(not self.busy)
            self.update_errors()
            self.changed.emit()
        except Exception as e:  # a timer slot: an exception that escapes here would close the whole application
            print("refresh error:", e, file=sys.stderr, flush=True)
            self.status.show_state(t("refresh_error"), "error")
            self.status.setToolTip(str(e))

    def clear_history(self):
        activity.clear(self.d)
        self.show_history()

    def show_history(self):
        entries = activity.entries(self.d)
        key = [(e["time"], e["kind"], e["name"]) for e in entries]
        if key == self.history_key:
            return
        self.history_key = key
        self.history.set_rows([self.history_row(e) for e in entries] or [Row(t("no_activity"))])
        self.s_history.set_count(len(entries))
        self.scan_cache()  # something changed, so the list of downloaded files did too

    def history_row(self, e):
        tint = {"downloaded": theme.ok(), "uploaded": theme.accent(), "freed": theme.muted(),
                "restored": theme.accent()}[e["kind"]]
        size = [human_size(e["size"])] if e["size"] else []
        if e["name"] == self.d.name:  # the whole cache was freed: there is no file to name
            return Row(t("act_freed_all"), " · ".join([*size, ago(e["time"])]), icon="trash", tint=tint)
        name = os.path.basename(e["name"].rstrip("/")) or e["name"]
        what = " · ".join([t("act_" + e["kind"]), *size, ago(e["time"])])
        return Row(name, what, icon=filetypes.icon_for(name, folder=e["kind"] == "freed"), tint=tint, tip=e["name"])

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
            head = QWidget()
            line = QHBoxLayout(head)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(6)
            line.addWidget(icon_label("arrow-up" if row["upload"] else "arrow-down", 14, theme.accent()))
            line.addWidget(QLabel(f"{t('uploading' if row['upload'] else 'downloading')} {row['name']}"), 1)
            self.transfer_rows.addWidget(head)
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
        limit = self.d.cache_bytes
        self.t_cache.set(t("cache_of", used=human_size(total), limit=human_size(limit)), total / limit if limit else None)
        rows = []
        for _m, rel, got, size in items:
            partial = "" if got >= size * 0.98 else t("partial", got=human_size(got), size=human_size(size))
            rows.append(Row(rel, partial, human_size(size)))
        self.files.set_rows(rows or [Row(t("no_cached"))])
        self.s_files.set_count(len(items))

    def scan_account(self):
        threading.Thread(target=lambda: self.account_done.emit(rclone_about(self.d.remote)), daemon=True).start()

    def on_account(self, info):
        if not info:
            self.t_acc.set(t("offline"))
            return
        used, total = info.get("used", 0), info.get("total", 0)
        text = t("used_of", used=human_size(used), total=human_size(total))
        self.t_acc.set(f"{text}  {self.d.note}".strip(), used / total if total else None)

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
