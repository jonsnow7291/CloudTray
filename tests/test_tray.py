import os
import subprocess
import sys
import tempfile
import unittest

# widgets need their own process: other tests may already have started Qt without a GUI
SCRIPT = r'''
from types import SimpleNamespace
from unittest import mock
from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon
app = QApplication([])
from cloudtray import config, mountpanel, syncpanel, trayicon, window
from cloudtray.i18n import t

def panel(state, problem=None):
    return SimpleNamespace(state=state, problem=problem)

# ---- the badge says how things are
assert trayicon.state_of([]) == "ok"
assert trayicon.state_of([panel("ok"), panel("ok")]) == "ok"
assert trayicon.state_of([panel("ok"), panel("active")]) == "active"
assert trayicon.state_of([panel("paused"), panel("paused")]) == "paused"
assert trayicon.state_of([panel("ok"), panel("paused")]) == "ok", "one that works is enough to say all is well"
assert trayicon.state_of([panel("active"), panel("error")]) == "error", "trouble comes before everything"
assert trayicon.state_of([panel("ok", problem="login")]) == "error"
images = {k: trayicon.pixmap(k, 32).toImage() for k in ("ok", "active", "paused", "error")}
assert len({id(i) for i in images.values()}) == 4 and all(not trayicon.pixmap(k, 32).isNull() for k in images)
assert images["ok"] != images["active"] != images["paused"] != images["error"], "each state looks different"
assert trayicon.icon("error") is trayicon.icon("error"), "drawn once, not at every refresh"
assert {s.width() for s in trayicon.icon("active").availableSizes()} >= {16, 22, 32, 48}

# ---- the window only changes the icon when the state changes
tmp = config.STATE_DIR
d = config.Drive(name="Drive", remote="gdrive:", mode="mount", local=tmp + "/m", web="https://drive.google.com")
sd = config.Drive(name="Proton", remote="proton:", mode="sync", local=tmp + "/p", web="https://drive.proton.me")
copy = config.Drive(name="Copy", remote="gdrive:Folder/", mode="sync", local=tmp + "/c")
tray = mock.Mock(spec=QSystemTrayIcon)
with mock.patch.object(mountpanel, "sd_show", return_value={"ActiveState": "active"}), mock.patch.object(syncpanel, "sd_show", return_value={}), \
     mock.patch.object(mountpanel.threading, "Thread"), mock.patch.object(syncpanel.threading, "Thread"):
    win = window.Window([d, sd, copy], tray, on_added=lambda: None)
    start = tray.setIcon.call_count
    win.update_tray(); win.update_tray()
    assert tray.setIcon.call_count == start, "nothing changed, nothing redrawn"
    win.panels[0].state = "active"; win.update_tray()
    assert tray.setIcon.call_count == start + 1 and win.tray_kind == "active"
    win.panels[0].state = "error"; win.update_tray()
    assert win.tray_kind == "error"

    # ---- the menu
    shown = []
    menu = window.build_tray_menu(win, lambda: shown.append(1), lambda: shown.append("quit"))
    top = [a.text() for a in menu.actions() if a.text()]
    assert top[:3] == [t("show_panel"), t("sync_all"), t("pause_all")], top
    assert t("settings") + "…" in top and t("quit") in top and t("add_cloud") not in top, "adding a cloud is in the settings"
    submenus = {a.text(): [x.text() for x in a.menu().actions()] for a in menu.actions() if a.menu()}
    assert set(submenus) == {"Drive", "Proton"}, "one per cloud, none for an offline copy: " + str(set(submenus))
    assert submenus["Drive"] == [t("open_folder"), t("on_web"), t("show_log")], submenus
    [a for a in menu.actions() if a.text() == t("quit")][0].trigger(); assert shown[-1] == "quit"
    opened = []
    win.open_settings = lambda: opened.append(1)
    [a for a in menu.actions() if a.text() == t("settings") + "…"][0].trigger(); assert opened and shown[-1] == 1, "it brings the window up first"

    # ---- with no system tray the window is the only way in, so closing it ends the program
    quits = []
    with mock.patch.object(window.QApplication, "quit", side_effect=lambda: quits.append(1)):
        event = QCloseEvent(); win.closeEvent(event); assert not event.isAccepted() and not quits, "normally it just hides"
        win.tray_missing = True
        event = QCloseEvent(); win.closeEvent(event); assert event.isAccepted() and quits
print("ok")
'''


class TrayTests(unittest.TestCase):
    def test_icon_badges_and_menu(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen", CLOUDTRAY_STATE_DIR=tmp + "/state",
                       CLOUDTRAY_CONFIG_DIR=tmp + "/config", LC_ALL="en_US.UTF-8")
            result = subprocess.run([sys.executable, "-c", SCRIPT], cwd=root, capture_output=True, text=True,
                                    env=env, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr[-2500:])
        self.assertIn("ok", result.stdout)


if __name__ == "__main__":
    unittest.main()
