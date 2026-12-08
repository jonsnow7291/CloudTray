"""Preferences of the application, behind the gear button of the panel."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QPushButton,
                             QVBoxLayout)

from . import __version__, autosplit, config, pause
from .i18n import choose_language, chosen_language, t
from .legend import LegendDialog


class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("settings"))
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.language = QComboBox()
        for value, label in (("", t("language_system")), ("es", "Español"), ("en", "English")):
            self.language.addItem(label, value)
        self.language.setCurrentIndex(self.language.findData(chosen_language()))
        form.addRow(t("language_label"), self.language)
        icons = QPushButton(t("help_icons"))
        icons.clicked.connect(lambda: LegendDialog(self).exec())
        form.addRow(t("legend_title"), icons)
        self.limit = QComboBox()
        for value in pause.LIMITS:
            self.limit.addItem(f"{value.replace('k', ' KB/s').replace('M', ' MB/s')}" if value else t("limit_none"), value)
        self.limit.setCurrentIndex(self.limit.findData(pause.limit()))
        form.addRow(t("limit_label"), self.limit)
        lay.addLayout(form)
        self.split = QCheckBox(t("autosplit"))
        self.split.setChecked(autosplit.enabled())
        lay.addWidget(self.split)
        version = QLabel(t("version_line", version=__version__))
        version.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(version)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(t("r_cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def apply(self):
        """Save the choices. Returns True if the application must reload to show them."""
        autosplit.set_enabled(self.split.isChecked())
        if self.limit.currentData() != pause.limit():
            pause.set_limit(self.limit.currentData(), config.load())
        language = self.language.currentData()
        if language == chosen_language():
            return False
        choose_language(language)
        return True
