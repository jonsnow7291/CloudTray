"""Change a cloud after adding it: its name and, for on-demand ones, cache size and folder."""
import os

from PyQt6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                             QLineEdit, QMessageBox, QPushButton, QVBoxLayout)

from . import config, errors, offline, units
from .i18n import t

CACHE_SIZES = ["1G", "2G", "5G", "10G", "20G", "50G"]


def check_folder(d, folder, drives):
    """"" if the on-demand cloud `d` can move to `folder`, otherwise why not."""
    folder = os.path.abspath(os.path.expanduser(folder))
    if folder == d.local:
        return ""
    if any(offline.parent_of(c, drives) and offline.parent_of(c, drives).id == d.id for c in drives):
        return t("ds_has_offline")
    if any(os.path.abspath(o.local) == folder for o in drives if o.id != d.id):
        return t("ds_taken")
    if folder == config.HOME or (os.path.exists(folder) and (not os.path.isdir(folder) or os.listdir(folder))):
        return t("w_err_folder_empty", path=folder)
    return ""


def apply(d, name, cache_size, folder):
    """Save the changes and restart the mount if they need it."""
    changes = {}
    if name.strip() and name.strip() != d.name:
        changes["name"] = name.strip()
    if d.mode == "mount":
        if cache_size != d.cache_size:
            changes["cache_size"] = cache_size
        if os.path.abspath(os.path.expanduser(folder)) != d.local:
            changes["local"] = folder
    if not changes:
        return False
    config.update_drive(d.id, changes)
    new = next(o for o in config.load() if o.id == d.id)
    if d.mode == "mount":
        units._systemctl("stop", d.mount_unit)
        units.install([new], say=lambda _m: None)
        units._systemctl("restart", new.mount_unit)
        if "local" in changes:
            try:
                os.rmdir(d.local)  # only if empty, which an unmounted folder is
            except OSError:
                pass
    else:
        units.install([new], say=lambda _m: None)
    return True


class DriveSettingsDialog(QDialog):
    def __init__(self, d, parent=None):
        super().__init__(parent)
        self.d = d
        self.setWindowTitle(t("ds_title", name=d.name))
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(d.name)
        form.addRow(t("w_name"), self.name)
        self.cache, self.folder = QComboBox(), QLineEdit(d.local.replace(config.HOME, "~"))
        sizes = CACHE_SIZES if d.cache_size in CACHE_SIZES else [d.cache_size, *CACHE_SIZES]
        self.cache.addItems(sizes)
        self.cache.setCurrentText(d.cache_size)
        if d.mode == "mount":
            form.addRow(t("w_cache"), self.cache)
            row = QHBoxLayout()
            browse = QPushButton(t("w_browse"))
            browse.clicked.connect(self.browse)
            row.addWidget(self.folder)
            row.addWidget(browse)
            form.addRow(t("w_folder"), row)
        lay.addLayout(form)
        note = QLabel(t("ds_note_mount" if d.mode == "mount" else "ds_note_sync"))
        note.setWordWrap(True)
        lay.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(t("r_cancel"))
        buttons.accepted.connect(self.check)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def browse(self):
        chosen = QFileDialog.getExistingDirectory(self, t("w_folder"), config.HOME)
        if chosen:
            self.folder.setText(chosen)

    def check(self):
        if self.d.mode == "mount":
            problem = check_folder(self.d, self.folder.text(), config.load())
            if problem:
                QMessageBox.warning(self, self.windowTitle(), problem)
                return
        self.accept()

    def save(self):
        return apply(self.d, self.name.text(), self.cache.currentText(), self.folder.text())


def editable(d):
    """Offline copies are not changed on their own: they follow the cloud they belong to."""
    return not (d.mode == "sync" and d.remote.endswith("/"))


def edit(d, parent=None):
    """Open the settings of a cloud and save them. True if something changed that needs the application to reload."""
    dialog = DriveSettingsDialog(d, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return False
    try:
        return dialog.save()
    except (ValueError, OSError, SystemExit) as e:
        QMessageBox.warning(parent, d.name, t("failed_with", detail=errors.explain(e)))
        return False
