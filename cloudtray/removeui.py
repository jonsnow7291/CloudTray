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
from .errorsview import ErrorsDialog
from .i18n import t
from .widgets import BadgeButton, styled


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
    """What the panels share: the periodic refresh, the errors button and removing the cloud."""
    HIDDEN_EVERY = 6  # while the window is closed and idle, look every 6th tick (30 s) instead of every 5 s
    _ticks = 0

    def tick(self):
        self._ticks += 1
        if self.window().isVisible() or self.state == "active" or self._ticks % self.HIDDEN_EVERY == 0:
            self.refresh()

    def errors_button(self):
        """The button that opens the errors; it carries the number of them, so nobody has to open it to know."""
        button = styled(BadgeButton(t("er_button")), "link")
        button.clicked.connect(lambda: ErrorsDialog(self.d, self).exec())
        self.error_buttons = [*getattr(self, "error_buttons", []), button]
        return button

    def update_errors(self):
        n = errors.count(self.d.log)
        for button in getattr(self, "error_buttons", []):
            button.set_count(n)
            button.setToolTip(t("er_count_tip", n=n) if n else "")

    def remove_cloud(self):
        """Ask how, and start removing. True if it started (the window reloads when it ends), False if cancelled."""
        dlg = RemoveDialog(self.d, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return False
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
        return True

    def _removed(self, code, proc):
        out = bytes(proc.readAll()).decode("utf-8", "replace").strip()
        if code == 0:
            restart = getattr(self.window(), "on_added", None)
            if restart:
                restart()
            return
        self.setEnabled(True)
        QMessageBox.warning(self, self.d.name, t("failed_with", detail=out.splitlines()[-1] if out else f"exit {code}"))
