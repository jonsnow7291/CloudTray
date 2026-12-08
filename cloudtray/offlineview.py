"""The "Offline" view of a drive: a tree of what is kept on this computer, with the controls of the selected folder."""
import os
import sys

from PyQt6.QtCore import QProcess, Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices, QIcon
from PyQt6.QtWidgets import QCheckBox, QHeaderView, QLabel, QMenu, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from . import autosplit
from .i18n import t
from .offline import MARKER
from .util import human_size

COPY, PATH = Qt.ItemDataRole.UserRole, Qt.ItemDataRole.UserRole + 1
MARKS = {"ok": "✔", "active": "🔄", "error": "⚠", "paused": "⏸"}


def folder_size(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            if name != MARKER:
                try:
                    total += os.lstat(os.path.join(root, name)).st_size
                except OSError:
                    pass
    return total


def entries(path):
    """Folders first, then files, without the internal marker."""
    try:
        with os.scandir(path) as it:
            found = [e for e in it if e.name != MARKER]
    except OSError:
        return []
    return sorted(found, key=lambda e: (not e.is_dir(), e.name.lower()))


def context_menu(widget, point, choices):
    """Show [(label, action, path)] at `point`; each one runs `cloudtray action` on its own process."""
    menu = QMenu(widget)
    for label, action, path in choices:
        menu.addAction(label).triggered.connect(
            lambda _checked, a=action, p=path: QProcess.startDetached(
                sys.executable, ["-m", "cloudtray", "action", a, p]))
    if choices:
        menu.exec(widget.viewport().mapToGlobal(point))


class OfflineView(QWidget):
    def __init__(self, panels, mount):
        super().__init__()
        self.panels, self.mount = panels, mount
        self.roots = []  # tree item of each offline folder, same order as panels
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([t("col_name"), t("col_size"), ""])
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2):
            self.tree.header().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setMinimumHeight(220)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.menu)
        self.stack = QStackedWidget()
        hint = QLabel(t("offline_hint"))
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addWidget(self.tree, 1)
        lay.addWidget(self.stack)
        split = QCheckBox(t("autosplit"))
        split.setChecked(autosplit.enabled())
        split.toggled.connect(autosplit.set_enabled)
        lay.insertWidget(1, split)

        nodes = {}  # cloud path -> item, so folders with a common parent share it
        for index, panel in enumerate(panels):
            self.stack.addWidget(panel)
            parts = panel.d.remote[len(panel.d.base_remote):].strip("/").split("/")
            parent = self.tree.invisibleRootItem()
            for depth, part in enumerate(parts):
                key = "/".join(parts[:depth + 1])
                if key not in nodes:
                    nodes[key] = QTreeWidgetItem(parent, [part])
                    nodes[key].setIcon(0, QIcon.fromTheme("folder"))
                parent = nodes[key]
            parent.setData(0, COPY, index)
            parent.setData(0, PATH, panel.d.local)
            parent.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
            self.roots.append(parent)
        for item in nodes.values():
            if item.data(0, COPY) is None:
                item.setExpanded(True)  # plain parents just group the offline folders

        self.tree.itemExpanded.connect(self.fill)
        self.tree.currentItemChanged.connect(self.select)
        self.tree.itemDoubleClicked.connect(self.open_item)
        timer = QTimer(self)
        timer.timeout.connect(lambda: self.isVisible() and self.refresh())  # sizing folders reads the disk
        timer.start(5000)
        if self.roots:
            self.tree.setCurrentItem(self.roots[0])

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def menu(self, point):
        item = self.tree.itemAt(point)
        local = item.data(0, PATH) if item else None
        if not local:
            return
        top = item
        while top.data(0, COPY) is None:
            top = top.parent()
        copy = self.panels[top.data(0, COPY)].d
        inside = os.path.relpath(local, copy.local)
        in_mount = os.path.join(self.mount.local, copy.remote[len(copy.base_remote):].rstrip("/"))
        if inside != ".":
            in_mount = os.path.join(in_mount, inside)
        context_menu(self.tree, point, [(t("m_open"), "open-offline", in_mount), (t("m_free"), "free", in_mount)])

    def fill(self, item):
        """Read a folder from disk when it is opened."""
        path = item.data(0, PATH)
        if not path:
            return
        item.takeChildren()
        for entry in entries(path):
            child = QTreeWidgetItem(item, [entry.name])
            child.setData(0, PATH, entry.path)
            if entry.is_dir():
                child.setIcon(0, QIcon.fromTheme("folder"))
                child.setText(1, human_size(folder_size(entry.path)))
                child.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
            else:
                child.setIcon(0, QIcon.fromTheme("text-x-generic"))
                child.setText(1, human_size(entry.stat().st_size))

    def select(self, item, _previous=None):
        while item is not None:
            index = item.data(0, COPY)
            if index is not None:
                self.stack.setCurrentIndex(index)
                return
            item = item.parent()

    def show_copy(self, index):
        self.tree.setCurrentItem(self.roots[index])

    def open_item(self, item, _column):
        path = item.data(0, PATH)
        if path and os.path.isfile(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def sync_children(self, item):
        """Update an open folder (and the open ones inside it) with what is on disk now."""
        if not item.isExpanded():
            return
        path = item.data(0, PATH)
        if path and [e.name for e in entries(path)] != [item.child(i).text(0) for i in range(item.childCount())]:
            opened = {item.child(i).data(0, PATH) for i in range(item.childCount()) if item.child(i).isExpanded()}
            self.fill(item)
            for i in range(item.childCount()):
                if item.child(i).data(0, PATH) in opened:
                    item.child(i).setExpanded(True)
        for i in range(item.childCount()):
            self.sync_children(item.child(i))

    def refresh(self):
        for i in range(self.tree.topLevelItemCount()):
            self.sync_children(self.tree.topLevelItem(i))
        for item, panel in zip(self.roots, self.panels):
            item.setText(1, human_size(folder_size(panel.d.local)))
            item.setText(2, MARKS.get(panel.state, ""))
