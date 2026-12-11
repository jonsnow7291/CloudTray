"""Ask where a new backup goes: which cloud and which folder in it."""
import os

from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                             QLineEdit, QMessageBox, QPushButton, QVBoxLayout)

from . import backup, config, theme
from .i18n import t
from .widgets import Card, dim, styled


class BackupDialog(QDialog):
    def __init__(self, source, mounts, parent=None):
        super().__init__(parent)
        self.mounts = mounts
        self.setWindowTitle(t("b_dialog"))
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        card = Card()
        form = QFormLayout(card)
        form.setContentsMargins(16, 14, 16, 14)
        form.setVerticalSpacing(10)
        form.addRow(t("col_folder"), QLabel(source.replace(config.HOME, "~")))
        self.cloud = QComboBox()
        self.cloud.addItems([d.name for d in mounts])
        self.cloud.currentIndexChanged.connect(self.update_preview)
        form.addRow(t("col_cloud"), self.cloud)
        row = QHBoxLayout()
        self.folder = QLineEdit(backup.default_folder())
        self.folder.textChanged.connect(self.update_preview)
        change, default = styled(QPushButton(t("b_change"))), styled(QPushButton(t("b_default")))
        change.clicked.connect(self.browse)
        default.clicked.connect(lambda: self.folder.setText(backup.default_folder()))
        for widget in (self.folder, change, default):
            row.addWidget(widget)
        form.addRow(t("b_location"), row)
        self.encrypt = QCheckBox(t("b_encrypt"))
        form.addRow("", self.encrypt)
        self.password, self.repeat = QLineEdit(), QLineEdit()
        for edit, label in ((self.password, "b_password"), (self.repeat, "b_repeat")):
            edit.setEchoMode(QLineEdit.EchoMode.Password)
            form.addRow(t(label), edit)
        self.warning = QLabel(t("b_encrypt_warning"))
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet(f"color: {theme.danger()}")
        form.addRow(self.warning)
        rows = [self.password, self.repeat, self.warning]

        def toggled(on):
            for widget in rows:
                form.setRowVisible(widget, on)
            self.adjustSize()

        self.encrypt.toggled.connect(toggled)
        toggled(False)
        lay.addWidget(card)
        self.name = os.path.basename(source.rstrip("/"))
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        lay.addWidget(self.preview)
        notes = dim(t("b_notes", days=backup.KEEP_DAYS))
        notes.setWordWrap(True)
        lay.addWidget(notes)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.check)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.update_preview()

    def check(self):
        if self.encrypt.isChecked():
            if len(self.password.text()) < backup.MIN_PASSWORD:
                QMessageBox.warning(self, self.windowTitle(), t("b_short_password", n=backup.MIN_PASSWORD))
                return
            if self.password.text() != self.repeat.text():
                QMessageBox.warning(self, self.windowTitle(), t("b_mismatch"))
                return
        self.accept()

    def mount(self):
        return self.mounts[self.cloud.currentIndex()]

    def update_preview(self):
        folder = self.folder.text().strip("/ ") or backup.default_folder()
        self.preview.setText(t("b_preview", path=f"{self.mount().name} / {folder} / {config.slug(self.name)}"))

    def browse(self):
        root = self.mount().local
        chosen = QFileDialog.getExistingDirectory(self, t("b_location"), root)
        if not chosen:
            return
        if chosen != root and not chosen.startswith(root + os.sep):
            QMessageBox.warning(self, self.windowTitle(), t("b_outside", path=root))
            return
        relative = os.path.relpath(chosen, root)
        self.folder.setText("" if relative == "." else relative)

    @classmethod
    def ask(cls, source, mounts, parent=None):
        """(mount, folder, password or None) chosen by the user, or None if cancelled."""
        dialog = cls(source, mounts, parent)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        password = dialog.password.text() if dialog.encrypt.isChecked() else None
        return dialog.mount(), dialog.folder.text(), password


class RecoverDialog(QDialog):
    """Where the encrypted backup is, its password, and where to put the files."""

    def __init__(self, mounts, parent=None):
        super().__init__(parent)
        self.mounts = mounts
        self.setWindowTitle(t("b_recover_title"))
        self.setMinimumWidth(540)
        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        hint = dim(t("b_recover_hint"))
        hint.setWordWrap(True)
        lay.addWidget(hint)
        card = Card()
        form = QFormLayout(card)
        form.setContentsMargins(16, 14, 16, 14)
        form.setVerticalSpacing(10)
        self.cloud = QComboBox()
        self.cloud.addItems([d.name for d in mounts])
        form.addRow(t("col_cloud"), self.cloud)
        self.folder, self.target, self.password = QLineEdit(), QLineEdit(), QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        for label, edit, browse in (("b_location", self.folder, self.browse_cloud),
                                    ("b_password", self.password, None), ("b_into", self.target, self.browse_target)):
            row = QHBoxLayout()
            row.addWidget(edit)
            if browse:
                button = styled(QPushButton(t("b_change")))
                button.clicked.connect(browse)
                row.addWidget(button)
            form.addRow(t(label), row)
        lay.addWidget(card)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.check)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def mount(self):
        return self.mounts[self.cloud.currentIndex()]

    def browse_cloud(self):
        root = self.mount().local
        start = os.path.join(root, backup.ROOT)
        chosen = QFileDialog.getExistingDirectory(self, t("b_location"), start if os.path.isdir(start) else root)
        if chosen.startswith(root + os.sep):
            self.folder.setText(os.path.relpath(chosen, root))
        elif chosen:
            QMessageBox.warning(self, self.windowTitle(), t("b_outside", path=root))

    def browse_target(self):
        chosen = QFileDialog.getExistingDirectory(self, t("b_restore_to"), config.HOME)
        if chosen:
            self.target.setText(chosen)

    def check(self):
        if not (self.folder.text().strip("/ ") and self.password.text() and self.target.text()):
            QMessageBox.warning(self, self.windowTitle(), t("w_err_required"))
            return
        self.accept()

    def cloud_path(self):
        return self.mount().remote + self.folder.text().strip("/ ")
