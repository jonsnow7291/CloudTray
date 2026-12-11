"""Preferences of the application, behind the gear button of the panel: categories on the left, options on the right."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel,
                             QListWidget, QListWidgetItem, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from . import __version__, autosplit, config, drivesettings, pause
from .i18n import choose_language, chosen_language, t
from .legend import LegendDialog
from .widgets import Card, dim, styled

SIDEBAR = ("QListWidget { background: transparent; border: none; outline: none; } "
           "QListWidget::item { padding: 9px 12px; border-radius: 8px; margin: 1px 0; } "
           "QListWidget::item:selected { background: palette(highlight); color: palette(highlighted-text); } "
           "QListWidget::item:hover:!selected { background: palette(midlight); }")


def page(title, *cards):
    """A page of the right side: its title and then cards, with the spare room below."""
    widget = QWidget()
    lay = QVBoxLayout(widget)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(12)
    lay.addWidget(QLabel(f"<b style='font-size:14pt'>{title}</b>"))
    for card in cards:
        lay.addWidget(card)
    lay.addStretch(1)
    return widget


def buttons_row(buttons):
    """Several buttons side by side, to put at the right end of a row."""
    box = QWidget()
    box.setProperty("right", True)
    lay = QHBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    for button in buttons:
        lay.addWidget(button)
    return box


def card_with_rows(rows):
    """A card with "label ... control" lines: buttons on the right, other controls filling the line.
    A row with no control (None) is a single widget across the card."""
    card = Card()
    grid = QGridLayout(card)
    grid.setContentsMargins(16, 14, 16, 14)
    grid.setVerticalSpacing(12)
    grid.setColumnStretch(1, 1)
    for n, (label, control) in enumerate(rows):
        if control is None:
            grid.addWidget(label, n, 0, 1, 2)
            continue
        grid.addWidget(QLabel(label) if isinstance(label, str) else label, n, 0)
        if isinstance(control, QPushButton) or control.property("right"):
            grid.addWidget(control, n, 1, Qt.AlignmentFlag.AlignRight)
        else:
            grid.addWidget(control, n, 1)
    return card


class SettingsDialog(QDialog):
    """Preferences, and the place to add a cloud or change one: `drives` are the clouds that exist."""

    def __init__(self, parent=None, drives=()):
        super().__init__(parent)
        self.reload = self.add_requested = False  # what the window has to do once this closes
        self.remove_requested = None  # the cloud to remove, if one was asked for
        self.setWindowTitle(t("settings"))
        self.setMinimumSize(720, 430)
        outer = QVBoxLayout(self)
        body = QHBoxLayout()
        body.setSpacing(18)
        self.menu = QListWidget()
        self.menu.setFixedWidth(170)
        self.menu.setStyleSheet(SIDEBAR)
        self.pages = QStackedWidget()
        for title, icon, content in ((t("settings_clouds"), "folder-cloud", self.clouds_page(drives)),
                                     (t("settings_general"), "preferences-system", self.general_page()),
                                     (t("settings_dolphin"), "system-file-manager", self.dolphin_page()),
                                     (t("settings_about"), "help-about", self.about_page())):
            self.menu.addItem(QListWidgetItem(QIcon.fromTheme(icon), title))
            self.pages.addWidget(content)
        self.menu.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.menu.setCurrentRow(0)
        body.addWidget(self.menu)
        body.addWidget(self.pages, 1)
        outer.addLayout(body, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(t("r_cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

    def clouds_page(self, drives):
        rows = []
        for d in drives:
            buttons = []
            if drivesettings.editable(d):
                change = styled(QPushButton(t("ds_button")))
                change.clicked.connect(lambda _checked, d=d: self.edit(d))
                buttons.append(change)
            remove = styled(QPushButton(t("r_button_offline" if not drivesettings.editable(d) else "r_button_short")), "danger")
            remove.clicked.connect(lambda _checked, d=d: self.remove(d))
            buttons.append(remove)
            rows.append((d.name, buttons_row(buttons)))
        card = card_with_rows(rows) if rows else card_with_rows([(dim(t("settings_no_clouds")), None)])
        add = styled(QPushButton(t("add_cloud")), "primary")
        add.clicked.connect(self.add_cloud)
        row = QHBoxLayout()
        row.addWidget(add)
        row.addStretch(1)
        holder = QWidget()
        holder.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        return page(t("settings_clouds"), card, holder)

    def general_page(self):
        self.language = QComboBox()
        for value, label in (("", t("language_system")), ("es", "Español"), ("en", "English")):
            self.language.addItem(label, value)
        self.language.setCurrentIndex(self.language.findData(chosen_language()))
        self.limit = QComboBox()
        for value in pause.LIMITS:
            self.limit.addItem(f"{value.replace('k', ' KB/s').replace('M', ' MB/s')}" if value else t("limit_none"), value)
        self.limit.setCurrentIndex(self.limit.findData(pause.limit()))
        return page(t("settings_general"), card_with_rows([(t("language_label"), self.language),
                                                           (t("limit_label"), self.limit)]))

    def dolphin_page(self):
        self.split = QCheckBox(t("autosplit"))
        self.split.setChecked(autosplit.enabled())
        icons = styled(QPushButton(t("help_icons")))
        icons.clicked.connect(lambda: LegendDialog(self).exec())
        return page(t("settings_dolphin"), card_with_rows([(self.split, None), (t("legend_title"), icons)]))

    def about_page(self):
        version = QLabel(t("version_line", version=__version__))
        version.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return page(t("settings_about"), card_with_rows([("CloudTray", version)]))

    def edit(self, d):
        if drivesettings.edit(d, self):
            self.reload = True

    def remove(self, d):
        self.remove_requested = d
        self.accept()  # the window asks how, and does it, once this has closed

    def add_cloud(self):
        self.add_requested = True
        self.accept()  # the choices made here are saved, then the window opens the wizard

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
