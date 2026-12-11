"""Panel of a drive that is kept as a two-way copy."""
import json
import os
import re
import sys
import threading
import time

from PyQt6.QtCore import pyqtSignal, QProcess, Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from . import config, errors, instant, offline, theme
from .config import CACHE_DIR, SYSTEMD_DIR
from .i18n import t
from .util import (
    ago,
    clock,
    epoch,
    human_size,
    inn,
    last_run,
    log_events,
    rclone_about,
    read_tail,
    released_folders,
    sd_show,
    sh,
)
from .removeui import RemoveMixin
from .widgets import Card, progress_bar, Row, RowList, Section, StatTile, status_label, styled, title_row


INTERVALS = [5, 10, 15, 30, 60]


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
        root.setSpacing(12)
        self.status = status_label()
        root.addLayout(title_row(d, self.status, d.local.replace(config.HOME, "~")))
        self.bar = progress_bar()
        root.addWidget(self.bar)

        tiles = QGridLayout()
        tiles.setSpacing(12)
        self.t_last, self.t_next = StatTile(t("last_sync")), StatTile(t("next_sync"))
        self.t_local, self.t_acc = StatTile(t("local_folder")), StatTile(t("account"))
        for i, tile in enumerate((self.t_last, self.t_next, self.t_local, self.t_acc)):
            tiles.addWidget(tile, i // 2, i % 2)
        root.addLayout(tiles)
        self.v_last, self.v_next, self.v_local = self.t_last.value, self.t_next.value, self.t_local.value
        self.account_row = [self.t_acc]

        self.folder_card = Card()
        folders = QVBoxLayout(self.folder_card)
        folders.setContentsMargins(12, 10, 12, 10)
        self.folder_title = QLabel(f"<b>{t('folders')}</b>  {t('folders_hint')}")
        folders.addWidget(self.folder_title)
        self.folder_list = QListWidget()
        self.folder_list.setMinimumHeight(130)
        self.folder_list.setFrameShape(QFrame.Shape.NoFrame)
        self.folder_list.setStyleSheet("QListWidget { background: transparent; }")
        self.folder_list.itemChanged.connect(self.on_folder_toggled)
        folders.addWidget(self.folder_list)
        root.addWidget(self.folder_card)
        self.op_label = QLabel("")
        self.op_label.setWordWrap(True)
        root.addWidget(self.op_label)

        self.compact = False
        self.changes = RowList(170)
        self.changes_section = Section("recent_changes", t("recent_changes"), self.changes, self.errors_button())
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
        self.b_sync, self.b_pause = styled(QPushButton(t("sync_now")), "primary"), styled(QPushButton(t("pause")))
        b_open, b_web = styled(QPushButton(t("open_folder"))), styled(QPushButton(t("on_web")))
        self.b_sync.clicked.connect(self.sync_now)
        self.b_pause.clicked.connect(self.toggle_pause)
        b_open.clicked.connect(self.open_folder)
        b_web.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(d.web)))
        for b in (self.b_sync, self.b_pause, b_open, b_web):
            btns.addWidget(b)
        root.addLayout(btns)
        if d.remote.endswith("/"):  # an offline copy hides the lists above, so its errors button goes here
            row = QHBoxLayout()
            row.addStretch(1)
            row.addWidget(self.errors_button())
            root.addLayout(row)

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
        for widget in (self.folder_card, self.op_label, self.changes_section, *self.account_row):
            widget.hide()

    # ---- folders ----
    def load_folders(self):
        if self.op_running:
            return

        def work():
            try:
                with open(self.sizes_file) as f:
                    sizes = json.load(f).get("sizes", {})
            except (OSError, ValueError, AttributeError):
                sizes = {}
            r = sh("rclone", "lsjson", self.d.remote, "--dirs-only", timeout=120)
            try:
                names = sorted(e["Name"] for e in json.loads(r.stdout))
            except (ValueError, KeyError, TypeError):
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
                except (ValueError, KeyError, TypeError):
                    pass  # rclone could not measure that folder now; it is tried again later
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
        self.folder_card.setVisible(bool(data) and not self.compact)  # a folder without subfolders has nothing to choose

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
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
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
                self.state, text = "active", t("working") if self.op_running else t("syncing")
            elif failed:
                self.state, text = "error", t("last_error")
                self.status.setToolTip(errors.last_problem(self.d.log))
            elif paused:
                self.state, text = "paused", t("paused")
            else:
                self.state, text = "ok", t("up_to_date")
            self.status.show_state(text, self.state)
            self.bar.setVisible(active)
            self.ts = ts

            self.v_last.setText(f"{clock(ts)}  ({ago(ts)})" if ts else "—")
            if active:
                self.v_next.setText(t("in_progress"))
            elif paused:
                self.v_next.setText(t("paused_next"))
            else:
                nxt = self.next_run()
                self.v_next.setText(f"{clock(nxt)}  ({inn(nxt)})" if nxt else "—")
            self.b_pause.setText(t("resume") if paused else t("pause"))
            self.b_sync.setEnabled(not active)

            events = [e for e in log_events(self.d.log) if offline.MARKER not in e[3]]
            self.changes.set_rows([self.change_row(*e) for e in events] or [Row(t("no_changes"))])
            self.changes_section.set_count(len(events))
            self.update_errors()
            self.changed.emit()
        except Exception as e:  # a timer slot: an exception that escapes here would close the whole application
            print("refresh error:", e, file=sys.stderr, flush=True)
            self.status.show_state(t("refresh_error"), "error")
            self.status.setToolTip(str(e))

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

    @staticmethod
    def change_row(hhmm, kind, direction, name):
        if kind == "deleted":
            icon, tint = "x", theme.danger()
        else:
            icon, tint = ("arrow-down", theme.ok()) if direction == "down" else ("arrow-up", theme.accent())
        return Row(name, f"{t('ev_' + kind)} · {hhmm}", icon=icon, tint=tint)

    def on_local(self, total, n):
        self.local_busy = False
        self.v_local.setText(f"{human_size(total)}  ·  {t('files', n=n)}")

    def scan_account(self):
        threading.Thread(target=lambda: self.account_done.emit(rclone_about(self.d.remote)), daemon=True).start()

    def on_account(self, info):
        if not info:
            self.t_acc.set(t("offline"))
            return
        used, total = info.get("used", 0), info.get("total", 0)
        text = t("used_of", used=human_size(used), total=human_size(total))
        self.t_acc.set(f"{text}  {self.d.note}".strip(), used / total if total else None)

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
