"""Main window, tray icon and entry point of the application."""
import os
import sys

from PyQt6.QtCore import pyqtSignal, QEvent, QProcess, Qt, QTimer, QUrl
from PyQt6.QtGui import QAction, QDesktopServices, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QSystemTrayIcon,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import actions, config, drivesettings, errors, health, ipc, offline, pause, trayicon, welcome
from .autosplit import AutoSplit
from .backupview import BackupView
from .errorsview import ErrorsDialog
from .i18n import t
from .offlineview import OfflineView
from .settings import SettingsDialog
from .trashview import TrashView
from .util import ago, sh
from .welcome import WelcomeView
from .mountpanel import MountPanel
from .syncpanel import SyncPanel
from .widgets import asset_icon, drive_pixmap, scrollable, Section


FIRST_CLOUD = "CLOUDTRAY_FIRST_CLOUD"


REOPEN = "CLOUDTRAY_REOPEN"  # set across a reload when the panel was open


class ProblemBanner(QWidget):
    """Red box on top of a panel while a drive needs attention, with a button to log in again."""

    def __init__(self, panel):
        super().__init__()
        self.panel, self.d, self.process = panel, panel.d, None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setStyleSheet("background: #b3261e; color: white; padding: 8px; border-radius: 6px")
        self.button = QPushButton(t("reconnect"))
        self.button.clicked.connect(self.reconnect)
        lay.addWidget(self.text)
        lay.addWidget(self.button)
        more = QPushButton(t("er_see"))
        more.setFlat(True)
        more.clicked.connect(lambda: ErrorsDialog(self.d, self).exec())
        lay.addWidget(more)
        self.hide()

    def check(self):
        try:
            problem, notify, last_ok = health.check(self.d)
        except Exception as e:  # a timer slot: see the refresh handlers
            print("health error:", e, file=sys.stderr, flush=True)
            self.panel.status.setToolTip(str(e))
            return
        self.panel.problem = problem
        if problem:
            key = "p_auth" if problem == "auth" else "p_stalled"
            message = t(key, name=self.d.name, since=ago(int(last_ok)))
            reason = errors.last_problem(self.d.log) if problem == "stalled" else ""
            if reason:
                message += " " + reason
            fixable = problem == "auth" and health.can_reconnect(self.d)
            if problem == "auth" and not fixable:
                message += " " + t("p_manual", remote=self.d.base_remote)
            self.text.setText(message)
            self.button.setVisible(fixable)
            if notify:
                actions.notify(self.d.name, message, critical=True)
        self.setVisible(bool(problem))
        self.panel.changed.emit()

    def reconnect(self):
        self.button.setEnabled(False)
        self.text.setText(t("p_browser"))
        self.process = p = QProcess(self)

        def done(code, _status):
            self.button.setEnabled(True)
            if code == 0:
                unit = self.d.mount_unit if self.d.mode == "mount" else self.d.sync_unit
                sh("systemctl", "--user", "reset-failed", unit)
                QProcess.startDetached("systemctl", ["--user", "restart", "--no-block", unit])
                self.text.setText(t("p_reconnected"))
                QTimer.singleShot(8000, self.check)
            else:
                self.text.setText(t("p_reconnect_failed", remote=self.d.base_remote))

        p.finished.connect(done)
        p.start("rclone", ["config", "reconnect", self.d.base_remote, "--auto-confirm"])
        QTimer.singleShot(300_000, p.kill)  # the browser login was abandoned


class Switcher(QWidget):
    """Equal-width buttons that choose which page is shown (a segmented control)."""

    STYLE = """
        QPushButton[segment="true"] { padding: 7px; border: 1px solid palette(mid); background: palette(button); }
        QPushButton[segment="true"]:hover:!checked { background: palette(midlight); }
        QPushButton[segment="true"]:checked { background: palette(highlight); color: palette(highlighted-text);
                              border-color: palette(highlight); font-weight: bold; }
        QPushButton[segment="true"]#first { border-top-left-radius: 6px; border-bottom-left-radius: 6px; }
        QPushButton[segment="true"]#last { border-top-right-radius: 6px; border-bottom-right-radius: 6px; }
    """

    changed = pyqtSignal()

    def __init__(self, pages):
        super().__init__()
        self.pages = [page for _label, page in pages]
        self.heights = [page.sizePolicy().verticalPolicy() for page in self.pages]
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        row.setSpacing(0)
        self.stack = QStackedWidget()
        self.buttons = []
        for i, (label, page) in enumerate(pages):
            button = QPushButton(label)
            button.setProperty("segment", True)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setObjectName("first" if i == 0 else "last" if i == len(pages) - 1 else "middle")
            button.clicked.connect(lambda _checked, n=i: self.setCurrentIndex(n))
            row.addWidget(button, 1)
            self.buttons.append(button)
            self.stack.addWidget(page)
        self.setStyleSheet(self.STYLE)
        lay.addLayout(row)
        lay.addWidget(self.stack)
        self.setCurrentIndex(0)

    def setCurrentIndex(self, i):
        self.buttons[i].setChecked(True)
        self.stack.setCurrentIndex(i)
        for n, page in enumerate(self.pages):  # only the page in view counts for the height of the whole
            policy = page.sizePolicy()
            policy.setVerticalPolicy(self.heights[n] if n == i else QSizePolicy.Policy.Ignored)
            page.setSizePolicy(policy)
        self.stack.updateGeometry()
        self.changed.emit()


class Window(QWidget):
    def __init__(self, drives, tray, on_added=None):
        super().__init__()
        self.tray, self.on_added = tray, on_added
        self.tray_kind = None
        self.tray_missing = False  # no system tray in this desktop: the window is then the only way in
        self.setWindowTitle("CloudTray")
        self.setWindowIcon(asset_icon("cloudtray.svg"))
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        self.panels = []
        self.tabs = None
        if drives:
            self.tabs = QTabWidget()
            lay.addWidget(self.tabs)
            for d in drives:
                panel = (MountPanel if d.mode == "mount" else SyncPanel)(d, tray)
                panel.problem = None
                panel.changed.connect(self.update_tray)
                for section in panel.findChildren(Section):  # the window follows what is opened or closed
                    section.toggled.connect(self.refit)
                self.panels.append(panel)
                banner = ProblemBanner(panel)
                panel.layout().insertWidget(1, banner)
                timer = QTimer(banner)
                timer.timeout.connect(banner.check)
                timer.start(60_000)
                QTimer.singleShot(5000, banner.check)
            self.tabs.setCornerWidget(self.gear_button(), Qt.Corner.TopRightCorner)
            self.add_tabs(drives)
            self.tabs.addTab(scrollable(BackupView(drives)), QIcon.fromTheme("document-save"), t("tab_backups"))
            self.tabs.currentChanged.connect(lambda _i: self.refit())
        else:
            self.setMinimumHeight(420)
            top = QHBoxLayout()
            top.addStretch(1)
            top.addWidget(self.gear_button())  # the language can be chosen from the very start
            lay.addLayout(top)
            lay.addWidget(WelcomeView(self.add_cloud))
        self.update_tray()

    def gear_button(self):
        gear = QToolButton()
        gear.setIcon(QIcon.fromTheme("configure", asset_icon("gear.svg")))
        gear.setToolTip(t("settings"))
        gear.setAutoRaise(True)
        gear.clicked.connect(self.open_settings)
        return gear

    def open_settings(self):
        dialog = SettingsDialog(self, [p.d for p in self.panels])
        accepted = dialog.exec() == SettingsDialog.DialogCode.Accepted
        changed = accepted and dialog.apply()
        if dialog.add_requested and self.add_cloud():
            return  # adding a cloud reloads everything
        if dialog.remove_requested:
            panel = next((p for p in self.panels if p.d.id == dialog.remove_requested.id), None)
            if panel is not None and panel.remove_cloud():
                return  # removing it reloads everything when it ends
        if (changed or dialog.reload) and self.on_added:
            self.on_added()  # reload with the new texts or the changed clouds

    def add_cloud(self):
        from .wizard import SetupWizard
        wiz = SetupWizard(self)
        first = not self.panels
        if wiz.exec() == SetupWizard.DialogCode.Accepted and self.on_added:
            if first:
                os.environ[FIRST_CLOUD] = "1"  # explain the next steps once the panel reloads
            self.on_added()
            return True
        return False

    def add_tabs(self, drives):
        """One tab per cloud. Offline folders go inside their cloud, in a second sub-tab."""
        self.places = {}  # drive id -> function that brings its panel to the front
        self.tab_drives = {}  # tab number -> its cloud, to repaint the icons when the theme changes
        copies = {}
        for panel in self.panels:
            parent = offline.parent_of(panel.d, drives)
            if parent:
                copies.setdefault(parent.id, []).append(panel)
        for panel in self.panels:
            if offline.parent_of(panel.d, drives):
                continue
            page, inner, view = panel, None, None
            mine = copies.get(panel.d.id, [])
            views = []
            if mine:
                for copy in mine:
                    copy.set_compact()
                view = OfflineView(mine, panel.d)
                views.append((t("tab_offline", n=len(mine)), view))
            if panel.d.mode == "mount" and "drive.google" in panel.d.web:
                views.append((t("tab_trash"), TrashView(panel.d)))
            if views:
                page = inner = Switcher([(t("tab_on_demand"), panel), *views])
                inner.changed.connect(self.refit)
            index = self.tabs.addTab(scrollable(page), self.tab_icon(panel.d), panel.d.name)
            self.tab_drives[index] = panel.d
            self.places[panel.d.id] = lambda i=index, w=inner: (self.tabs.setCurrentIndex(i),
                                                                w and w.setCurrentIndex(0))
            for n, copy in enumerate(mine):
                self.places[copy.d.id] = lambda i=index, w=inner, n=n, v=view: (
                    self.tabs.setCurrentIndex(i), w.setCurrentIndex(1), v.show_copy(n))

    @staticmethod
    def tab_icon(d):
        return QIcon(drive_pixmap(d, 18, tile=False))

    def changeEvent(self, event):
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            if self.tabs:
                for index, d in getattr(self, "tab_drives", {}).items():
                    self.tabs.setTabIcon(index, self.tab_icon(d))
            self.tray_kind = None  # the badge colors follow the theme
            self.update_tray()
        super().changeEvent(event)

    def page(self):
        page = self.tabs.currentWidget()
        return page.widget() if isinstance(page, QScrollArea) else page

    def refit(self):
        QTimer.singleShot(0, self.fit_screen)  # after the layout has taken the change

    def fit_screen(self):
        """As tall as what is in view needs, but never taller than the screen."""
        screen = self.screen()
        area = self.tabs.currentWidget() if self.tabs else None
        if screen is None or not isinstance(area, QScrollArea):
            return
        QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)  # so the size asked for is the new one
        chrome = self.height() - area.viewport().height() if self.isVisible() else 110  # tabs, button, margins
        room = screen.availableGeometry().height() - 60
        self.resize(max(self.width(), self.minimumSizeHint().width()),
                    min(area.widget().sizeHint().height() + chrome, room))

    def place(self):
        """Which tab and view are open, as "tab:view", to come back to them after a reload."""
        if not self.tabs:
            return "0:0"
        page = Window.page(self)
        view = page.stack.currentIndex() if isinstance(page, Switcher) else 0
        return f"{self.tabs.currentIndex()}:{view}"

    def go_to(self, place):
        try:
            tab, view = (int(n) for n in place.split(":"))
        except ValueError:
            return
        if not self.tabs or not 0 <= tab < self.tabs.count():
            return
        self.tabs.setCurrentIndex(tab)
        page = Window.page(self)
        if isinstance(page, Switcher) and 0 <= view < len(page.buttons):  # the view may be gone
            page.setCurrentIndex(view)

    def focus_drive(self, ident):
        if self.tabs and ident in self.places:
            self.places[ident]()

    def update_tray(self):
        kind = trayicon.state_of(self.panels)
        if kind != self.tray_kind:  # drawn only when it changes, not at every refresh
            self.tray_kind = kind
            self.tray.setIcon(trayicon.icon(kind))
        self.tray.setToolTip("\n".join(f"{p.d.name}: {t('tip_attention') if p.problem else p.summary()}" for p in self.panels) or "CloudTray")

    def closeEvent(self, ev):
        if self.tray_missing:  # hiding it would leave nothing to bring it back with
            ev.accept()
            QApplication.quit()
            return
        ev.ignore()
        self.hide()


def build_tray_menu(win, show, quit_app):
    """What the right click on the tray icon offers: the panel, each cloud with its own few actions, the settings."""
    menu = QMenu()

    def add(label, fn, into=menu):
        action = QAction(label, into)
        action.triggered.connect(lambda _checked=False: fn())
        into.addAction(action)
        return action

    add(t("show_panel"), lambda: show())
    add(t("sync_all"), lambda: [p.sync_now() for p in win.panels])
    pausing = QAction(t("pause_all"), menu)
    pausing.setCheckable(True)
    pausing.setChecked(pause.is_paused())

    def set_paused(on):
        (pause.pause_all if on else pause.resume_all)()
        for panel in win.panels:
            panel.refresh()

    pausing.toggled.connect(set_paused)
    menu.addAction(pausing)
    menu.addSeparator()
    for panel in win.panels:
        if not drivesettings.editable(panel.d):
            continue  # an offline copy goes with its cloud
        sub = menu.addMenu(QIcon(drive_pixmap(panel.d, 16, tile=False)), panel.d.name)
        add(t("open_folder"), panel.open_folder, sub)
        if panel.d.web:
            add(t("on_web"), lambda p=panel: QDesktopServices.openUrl(QUrl(p.d.web)), sub)
        add(t("show_log"), panel.open_log, sub)
    if win.panels:
        menu.addSeparator()
    add(t("settings") + "…", lambda: (show(), win.open_settings()))
    menu.addSeparator()
    add(t("quit"), quit_app)
    return menu


def main():
    if ipc.send("show"):
        return 0  # already running: it brings its window to the front
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("CloudTray")
    app.setDesktopFileName("cloudtray")
    app.setWindowIcon(asset_icon("cloudtray.svg"))
    try:
        from . import integration
        integration.write_overlay_map(config.load())
    except OSError:
        pass
    listener = ipc.Listener()
    tray = QSystemTrayIcon(asset_icon("cloudtray-symbolic.svg"))

    def restart():
        if win.isVisible():  # adding or removing a cloud must not make the panel vanish
            os.environ[REOPEN] = win.place()
        listener.server.close()
        tray.hide()
        os.execv(sys.executable, [sys.executable, "-m", "cloudtray"])

    win = Window(config.load(), tray, on_added=restart)
    drives = config.load()
    AutoSplit([(m.local, m.local + "-offline") for m in drives
               if any(offline.parent_of(c, drives) is m for c in drives)], parent=win)

    def show(ident=None):
        for p in win.panels:
            p.refresh()
            for fn in ("scan_local", "scan_cache"):
                if hasattr(p, fn):
                    getattr(p, fn)()
        if ident:
            win.focus_drive(ident)
        if not win.isVisible():
            win.fit_screen()
        win.show()
        win.raise_()
        win.activateWindow()

    listener.received.connect(lambda msg: restart() if msg == "reload"
                              else show(msg.split(":", 1)[1] if msg.startswith("show:") else None))

    if pause.is_paused():
        pause.pause_all()  # after a restart the timers come back on their own: keep them paused
    menu = build_tray_menu(win, show, app.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: (win.hide() if win.isVisible() else show())
        if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
    tray.show()
    if not QSystemTrayIcon.isSystemTrayAvailable():
        win.tray_missing = True  # the window stays open and closing it ends the program, so nobody is left without a way in
        show()
        actions.notify("CloudTray", t("tray_missing"), critical=False)
    place = os.environ.pop(REOPEN, None)
    if place:
        show()
        win.go_to(place)
    elif welcome.first_launch_pending():
        show()  # right after installing, an icon next to the clock alone looks like nothing happened
    if os.environ.pop(FIRST_CLOUD, None) and win.panels:
        show()
        welcome.next_steps(win.panels[0].d, win)
    return app.exec()
