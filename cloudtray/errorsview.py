"""The details window: what went wrong, in plain words and as rclone said it."""
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QHeaderView, QLabel, QPlainTextEdit, QPushButton,
                             QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from . import errors
from .i18n import t


class ErrorsDialog(QDialog):
    def __init__(self, d, parent=None):
        super().__init__(parent)
        self.d = d
        self.setWindowTitle(t("er_title", name=d.name))
        self.resize(640, 460)
        lay = QVBoxLayout(self)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setHeaderLabels([t("er_when"), t("er_what")])
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        lay.addWidget(self.tree, 2)
        lay.addWidget(QLabel(t("er_technical")))
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        lay.addWidget(self.detail, 1)
        note = QLabel(t("er_note"))
        note.setWordWrap(True)
        lay.addWidget(note)
        row = QHBoxLayout()
        copy, log, close = QPushButton(t("er_copy")), QPushButton(t("er_log")), QPushButton(t("close"))
        copy.clicked.connect(self.copy)
        log.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(d.log)))
        close.clicked.connect(self.accept)
        for button in (copy, log):
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
        self.tree.currentItemChanged.connect(self.show_detail)
        for when, plain, technical in errors.problems(d.log):
            item = QTreeWidgetItem(self.tree, [when[5:16], plain or technical])
            item.setData(0, Qt.ItemDataRole.UserRole, technical)
            item.setToolTip(1, plain or technical)
        if self.tree.topLevelItemCount():
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
        else:
            QTreeWidgetItem(self.tree, ["", t("er_none")])
        copy.setEnabled(bool(errors.problems(d.log)))

    def show_detail(self, item, _previous=None):
        self.detail.setPlainText((item.data(0, Qt.ItemDataRole.UserRole) or "") if item else "")

    def report(self):
        """The selected problem, ready to paste, without personal data."""
        item = self.tree.currentItem()
        technical = item.data(0, Qt.ItemDataRole.UserRole) if item else ""
        return errors.redact(f"{item.text(0)}  {technical}") if technical else ""

    def copy(self):
        QApplication.clipboard().setText(self.report())
