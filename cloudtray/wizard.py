"""Setup wizard: connect a cloud with rclone and configure how CloudTray manages it."""
import json
import os
import re
import sys
import time

from PyQt6.QtCore import QProcess, Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QButtonGroup, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QPlainTextEdit,
    QProgressBar, QPushButton, QRadioButton, QVBoxLayout, QWidget, QWizard, QWizardPage,
)

from . import config, errors, theme, units
from .rcloneconfig import ConfigFlow, default_of
from .i18n import language, t
from .util import human_size, sh

PROVIDERS = [
    dict(key="gdrive", label="Google Drive", rtype="drive", mode="mount", web="https://drive.google.com",
         note="(includes Gmail and Photos)", fields=[("client_id", "w_f_client_id", False),
                                                      ("client_secret", "w_f_client_secret", True)],
         fixed={"scope": "drive"}, help="w_google_help",
         links=[("w_open_guide", "https://jonsnow7291.github.io/CloudTray/nubes.html#google"),
                ("w_open_console", "https://console.cloud.google.com")]),
    dict(key="proton", label="Proton Drive", rtype="protondrive", mode="sync", web="https://drive.proton.me",
         note="", fields=[("username", "w_f_username", False), ("password", "w_f_password", True),
                          ("2fa", "w_f_2fa", False)], fixed={}, help="w_proton_help", links=[]),
    dict(key="onedrive", label="OneDrive", rtype="onedrive", mode="mount", web="https://onedrive.live.com",
         note="", fields=[], fixed={}, help="w_oauth_help", links=[]),
    dict(key="dropbox", label="Dropbox", rtype="dropbox", mode="mount", web="https://www.dropbox.com",
         note="", fields=[], fixed={}, help="w_oauth_help", links=[]),
    dict(key="existing", label=None, rtype=None, mode="mount", web="", note="", fields=[], fixed={}, help="",
         links=[]),
]
BY_KEY = {p["key"]: p for p in PROVIDERS}
CACHE_SIZES = ["2G", "5G", "10G", "20G"]
INTERVALS = [5, 10, 30, 60]


def log_error(message):
    """Keep wizard errors in a file so they can be reported later."""
    try:
        os.makedirs(config.STATE_DIR, exist_ok=True)
        with open(f"{config.STATE_DIR}/wizard.log", "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + message + "\n")
    except OSError:
        pass


def list_remotes():
    out = sh("rclone", "listremotes").stdout.split()
    return [r for r in out if r.endswith(":")]


def remote_types():
    """{"name": "backend type"} for every remote saved in rclone."""
    found = {}
    for line in sh("rclone", "listremotes", "--long").stdout.splitlines():
        parts = line.split()
        # the encrypting wrappers of backups are internal, not clouds to add
        if len(parts) >= 2 and parts[0].endswith(":") and not parts[0].startswith("cloudtray-crypt-"):
            found[parts[0][:-1]] = parts[1]
    return found


def remote_label(name, rtype, used_by="", usage=None):
    """One line that tells remotes apart, e.g. "onedrive · OneDrive · 410 MB of 5.4 GB"."""
    service = next((p["label"] for p in PROVIDERS if p["rtype"] == rtype), rtype)
    parts = [name, service]
    if usage is False:
        parts.append(t("w_no_answer"))
    elif usage:
        parts.append(t("used_of", used=human_size(usage.get("used", 0)), total=human_size(usage.get("total", 0))))
    if used_by:
        parts.append(t("w_in_use", name=used_by))
    return " · ".join(parts)


def unique_remote_name(base, taken):
    taken = {r.rstrip(":") for r in taken}
    name, i = base, 2
    while name in taken:
        name, i = f"{base}{i}", i + 1
    return name


def create_args(provider, values):
    """key=value arguments for `rclone config create`. Secrets are obscured by rclone itself."""
    args = []
    for key, _label, _secret in provider["fields"]:
        if values.get(key):
            args.append(f"{key}={values[key]}")
    args += [f"{k}={v}" for k, v in provider["fixed"].items()]
    return args


def build_create_cmd(provider, name, values):
    return ["rclone", "config", "create", name, provider["rtype"], *create_args(provider, values)]


def default_folder(provider_label):
    return "~/" + re.sub(r"[^A-Za-z0-9]+", "", provider_label or "Cloud")


class ProviderPage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle(t("w_title"))
        self.setSubTitle(t("w_pick"))
        lay = QVBoxLayout(self)
        self.group = QButtonGroup(self)
        for i, p in enumerate(PROVIDERS):
            rb = QRadioButton(p["label"] or t("w_existing"))
            self.group.addButton(rb, i)
            lay.addWidget(rb)
            if p["key"] != "existing":
                hint = QLabel(t(f"w_hint_{p['key']}"))
                hint.setWordWrap(True)
                hint.setStyleSheet("margin-left: 26px; font-size: 9pt; font-style: italic")
                lay.addWidget(hint)
            if i == 0:
                rb.setChecked(True)
        lay.addStretch(1)

    def provider(self):
        return PROVIDERS[self.group.checkedId()]


class AccountPage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle(t("w_account"))
        self.connected = False
        self.proc = None
        self.edits = {}
        self.lay = QVBoxLayout(self)
        self.body = QWidget()
        self.lay.addWidget(self.body)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setTextVisible(False)
        self.bar.hide()
        self.btn = QPushButton(t("w_connect"))
        self.btn.clicked.connect(self.connect_clicked)
        for w in (self.btn, self.bar, self.status):
            self.lay.addWidget(w)
        self.lay.addStretch(1)

    def initializePage(self):
        p = self.wizard().provider = self.wizard().page(0).provider()
        self.connected = False
        self.status.setText("")
        self.setSubTitle("")
        # rebuild the body
        self.lay.removeWidget(self.body)
        self.body.hide()
        self.body.setParent(None)
        self.body.deleteLater()
        self.body = QWidget()
        self.lay.insertWidget(0, self.body)
        form = QFormLayout(self.body)
        self.edits = {}
        if p["key"] == "existing":
            self.combo = QComboBox()
            self.fill_remotes()
            form.addRow(t("w_remote_pick"), self.combo)
            self.btn.setText(t("w_use"))
        else:
            self.btn.setText(t("w_connect"))
            if p["help"]:
                help_label = QLabel(t(p["help"]))
                help_label.setWordWrap(True)
                form.addRow(help_label)
            used = {d.base_remote for d in config.load()}
            saved = [n for n, rtype in remote_types().items() if rtype == p["rtype"]]
            if saved:  # connecting again would only create a duplicate
                names = ", ".join(remote_label(n, p["rtype"], t("w_yes") if f"{n}:" in used else "") for n in saved)
                warning = QLabel(t("w_already_saved", names=names))
                warning.setWordWrap(True)
                warning.setStyleSheet("color: #e67e22")
                form.addRow(warning)
            for text_key, url in p["links"]:
                link = QPushButton(t(text_key))
                link.clicked.connect(lambda _=False, u=url: QDesktopServices.openUrl(QUrl(u)))
                form.addRow(link)
            for key, label, secret in p["fields"]:
                edit = QLineEdit()
                if secret:
                    edit.setEchoMode(QLineEdit.EchoMode.Password)
                self.edits[key] = edit
                form.addRow(t(label), edit)
        self.completeChanged.emit()

    def fill_remotes(self):
        """List saved remotes, unused ones first, and ask each one for its usage in the background."""
        # offline copies share the login of their cloud: name the cloud itself
        used = {d.base_remote: d.name for d in sorted(config.load(), key=lambda d: not d.remote.endswith("/"))}
        saved = sorted(remote_types().items(), key=lambda item: f"{item[0]}:" in used)
        for name, rtype in saved:
            used_by = used.get(f"{name}:", "")
            self.combo.addItem(remote_label(name, rtype, used_by), name)
            process = QProcess(self.combo)

            def done(code, _status, p=process, n=name, k=rtype, u=used_by):
                try:
                    usage = json.loads(bytes(p.readAllStandardOutput())) if code == 0 else False
                except ValueError:
                    usage = False
                self.combo.setItemText(self.combo.findData(n), remote_label(n, k, u, usage))

            process.finished.connect(done)
            process.start("rclone", ["about", f"{name}:", "--json"])
            QTimer.singleShot(30_000, process.kill)

    def isComplete(self):
        return self.connected

    def connect_clicked(self):
        wiz, p = self.wizard(), self.wizard().provider
        if p["key"] == "existing":
            name = self.combo.currentData()
            if not name:
                return
            if any(d.remote == f"{name}:" for d in config.load()):
                self.status.setText(t("w_taken", remote=name))
                return
            wiz.remote = f"{name}:"
            self.connected = True
            self.status.setText(t("w_connected", remote=wiz.remote))
            self.completeChanged.emit()
            return
        values = {k: e.text().strip() for k, e in self.edits.items()}
        required = [k for k, _l, _s in p["fields"] if k != "2fa"]
        if any(not values.get(k) for k in required):
            self.status.setText(t("w_err_required"))
            return
        name = unique_remote_name(p["key"], list_remotes())
        self.name = name
        self.btn.setEnabled(False)
        self.bar.show()
        self.status.setText(t("w_connecting"))
        self.flow = ConfigFlow(name, p["rtype"], create_args(p, values), self.ask_question, self)
        self.flow.done.connect(self.connect_done)
        wiz.flow = self.flow
        self.flow.start()

    def ask_question(self, option):
        lines = (option.get("Help") or "").strip().splitlines()
        text = lines[0] if lines else option.get("Name", "")
        examples = option.get("Examples") or []
        if examples:
            items = [self.example_label(e) for e in examples]
            item, ok = QInputDialog.getItem(self, t("w_title"), text, items, 0, False)
            return examples[items.index(item)]["Value"] if ok else None
        value, ok = QInputDialog.getText(self, t("w_title"), text, text=default_of(option) or "")
        return value if ok else None

    @staticmethod
    def example_label(example):
        value, help_text = str(example.get("Value", "")), example.get("Help", "")
        short = value if len(value) <= 28 else value[:25] + "…"
        return f"{help_text}  [{short}]" if help_text else short

    def connect_done(self, ok, detail):
        self.bar.hide()
        self.btn.setEnabled(True)
        if ok and f"{self.name}:" in list_remotes():
            self.wizard().remote = f"{self.name}:"
            self.connected = True
            self.status.setText(t("w_connected", remote=f"{self.name}:"))
        else:
            sh("rclone", "config", "delete", self.name)  # rclone creates the remote early; do not leave it half-done
            hint = ("\n" + t("w_hint_drive")) if ("ObjectHandle" in detail or "query root" in detail) else ""
            self.status.setText(t("w_fail", detail=errors.explain(detail or "?")) + hint)
            self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            log_error(f"connect {self.name} failed: {detail}")
        self.wizard().flow = None
        self.completeChanged.emit()


class OptionsPage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle(t("w_options"))
        form = QFormLayout(self)
        self.name = QLineEdit()
        form.addRow(t("w_name"), self.name)
        row = QHBoxLayout()
        self.folder = QLineEdit()
        browse = QPushButton(t("w_browse"))
        browse.clicked.connect(self.browse)
        row.addWidget(self.folder, 1)
        row.addWidget(browse)
        form.addRow(t("w_folder"), row)

        self.mode_mount = QRadioButton(t("w_mode_mount_t"))
        self.mode_sync = QRadioButton(t("w_mode_sync_t"))
        form.addRow(QLabel(f"<b>{t('w_mode')}</b>"))
        form.addRow(self.mode_mount)
        form.addRow(self.describe(t("w_mode_mount")))
        form.addRow(self.mode_sync)
        form.addRow(self.describe(t("w_mode_sync")))
        self.cache = QComboBox()
        self.cache.addItems(CACHE_SIZES)
        self.cache.setCurrentText("5G")
        self.interval = QComboBox()
        for m in INTERVALS:
            self.interval.addItem(t("hour") if m == 60 else t("minutes", n=m), m)
        self.interval.setCurrentIndex(1)
        form.addRow(t("w_cache"), self.cache)
        form.addRow(t("w_interval"), self.interval)
        self.error = QLabel("")
        self.error.setStyleSheet(f"color: {theme.danger()}")
        self.error.setWordWrap(True)
        form.addRow(self.error)
        self.mode_mount.toggled.connect(self.update_enabled)

    @staticmethod
    def describe(text):
        lab = QLabel(text)
        lab.setWordWrap(True)
        lab.setStyleSheet("color: palette(mid); margin-left: 22px")
        return lab

    def initializePage(self):
        p = self.wizard().provider
        label = p["label"] or self.wizard().remote.rstrip(":")
        self.name.setText(label)
        self.folder.setText(default_folder(label))
        (self.mode_sync if p["mode"] == "sync" else self.mode_mount).setChecked(True)
        self.update_enabled()

    def update_enabled(self):
        mount = self.mode_mount.isChecked()
        self.cache.setEnabled(mount)
        self.interval.setEnabled(not mount)

    def browse(self):
        start = os.path.expanduser(self.folder.text()) or os.path.expanduser("~")
        chosen = QFileDialog.getExistingDirectory(self, t("w_folder"), start)
        if chosen:
            home = os.path.expanduser("~")
            self.folder.setText("~" + chosen[len(home):] if chosen.startswith(home) else chosen)

    def entry(self):
        p = self.wizard().provider
        mount = self.mode_mount.isChecked()
        entry = dict(name=self.name.text().strip(), remote=self.wizard().remote,
                     mode="mount" if mount else "sync", local=self.folder.text().strip())
        if p["web"]:
            entry["web"] = p["web"]
        if p["note"]:
            entry["note"] = p["note"]
        if mount:
            entry["cache_size"] = self.cache.currentText()
        else:
            entry["interval"] = self.interval.currentData()
        return entry

    def validatePage(self):
        e = self.entry()
        if not e["name"] or not e["local"]:
            self.error.setText(t("w_err_required"))
            return False
        local = os.path.expanduser(e["local"])
        if e["mode"] == "mount" and os.path.isdir(local) and os.listdir(local) and not os.path.ismount(local):
            self.error.setText(t("w_err_folder_empty", path=local))
            return False
        taken = {d.id for d in config.load()}
        if config.slug(e["remote"]) in taken:
            self.error.setText(t("w_err_exists", remote=e["remote"]))
            return False
        self.error.setText("")
        self.wizard().entry = e
        return True


class InstallPage(QWizardPage):
    def __init__(self):
        super().__init__()
        self.setTitle(t("w_install"))
        self.done = False
        lay = QVBoxLayout(self)
        self.label = QLabel(t("w_installing"))
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setTextVisible(False)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        for w in (self.label, self.bar, self.log):
            lay.addWidget(w)

    def initializePage(self):
        self.done = False
        self.log.clear()
        self.bar.show()
        self.label.setText(t("w_installing"))
        QTimer.singleShot(200, self.run)

    def isComplete(self):
        return self.done

    def say(self, text):
        self.log.appendPlainText(text)

    def run(self):
        wiz = self.wizard()
        try:
            if config.slug(wiz.entry["remote"]) not in {d.id for d in config.load()}:
                config.append_drive(wiz.entry)
            drive = next(d for d in config.load() if d.id == config.slug(wiz.entry["remote"]))
            units.install([drive], say=self.say)
        except Exception as e:  # shown to the user, the wizard stays on this page
            self.finish(False, str(e))
            return
        wiz.drive = drive
        if drive.mode == "sync":
            self.label.setText(t("w_first_sync"))
            proc = QProcess(self)
            proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
            proc.readyReadStandardOutput.connect(lambda: self.say(bytes(proc.readAll()).decode("utf-8", "replace").strip()))
            proc.finished.connect(lambda code, _s: self.finish(code == 0, f"first-sync exit {code}"))
            proc.start(sys.executable, ["-m", "cloudtray", "first-sync", drive.id])
            self.proc = proc
        else:
            self.finish(True, "")

    def finish(self, ok, detail):
        self.bar.hide()
        self.done = ok
        if not ok:
            log_error(f"install failed: {detail}")
        self.label.setText(t("w_done") if ok else t("failed_with", detail=detail))
        self.completeChanged.emit()


class SetupWizard(QWizard):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("w_title"))
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.setMinimumSize(560, 480)
        if language() == "es":
            self.setButtonText(QWizard.WizardButton.NextButton, "Siguiente >")
            self.setButtonText(QWizard.WizardButton.BackButton, "< Atrás")
            self.setButtonText(QWizard.WizardButton.CancelButton, "Cancelar")
            self.setButtonText(QWizard.WizardButton.FinishButton, "Finalizar")
        self.provider = None
        self.remote = ""
        self.entry = {}
        self.drive = None
        self.flow = None
        for page in (ProviderPage(), AccountPage(), OptionsPage(), InstallPage()):
            self.addPage(page)

    def reject(self):
        if self.flow is not None:  # closed in the middle of the login: stop rclone and drop the partial remote
            self.flow.cancel()
            sh("rclone", "config", "delete", self.page(1).name)
            self.flow = None
        super().reject()
