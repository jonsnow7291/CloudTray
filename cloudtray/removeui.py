"""Dialog and menu entries to remove a cloud completely."""
import sys

from PyQt6.QtCore import QProcess
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from . import config, errors, theme
from .drivesettings import DriveSettingsDialog
from .errorsview import ErrorsDialog
from .i18n import t
from .widgets import styled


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
        button = styled(QPushButton(t("r_button_offline" if copy else "r_button")), "danger")
        button.clicked.connect(self.remove_cloud)
        row.addWidget(button)
        row.addStretch(1)
        if not copy:
            change = styled(QPushButton(t("ds_button")), "link")
            change.clicked.connect(self.change_settings)
            row.addWidget(change)
        details = styled(QPushButton(t("er_button")), "link")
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
