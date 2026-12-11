import os
import subprocess
import sys
import tempfile
import unittest

# widgets need their own process: other tests may already have started Qt without a GUI
SCRIPT = r'''
import json, time
from unittest import mock
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QFocusEvent
from PyQt6.QtTest import QTest
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton, QSystemTrayIcon, QVBoxLayout, QWidget
app = QApplication([])
from cloudtray import activity, config, i18n, mountpanel, syncpanel, theme, widgets, window
from cloudtray.i18n import t
widgets.ANIMATIONS = False  # the checks below want the final state at once; the motion is tested at the end

# ---- collapsible sections remember how they were left
body = QWidget()
section = widgets.Section("demo", "Demo", body)
assert section.head.arrowType() == Qt.ArrowType.RightArrow and body.isHidden(), "closed by default"
section.show(); section.head.setChecked(True)
assert section.head.arrowType() == Qt.ArrowType.DownArrow and not body.isHidden()
again = widgets.Section("demo", "Demo", QWidget())
assert not again.body.isHidden(), "left open: opens again"
section.head.setChecked(False)
later = widgets.Section("demo", "Demo", QWidget())
assert later.body.isHidden(), "left closed: stays closed"
section.set_count(3); assert section.count.text() == "3" and not section.count.isHidden()
section.set_count(0); assert section.count.isHidden()
emitted = []
section.toggled.connect(lambda: emitted.append(1)); section.head.setChecked(True)
assert emitted, "the window needs to know to resize"

# ---- figures with a bar
tile = widgets.StatTile("Cache")
tile.show(); tile.set("1 of 4", 0.25); assert tile.bar.value() == 250 and tile.bar.isVisible()
tile.set("tiny", 0.0001); assert tile.bar.value() >= 5, "a little use is still visible"
tile.set("over", 3); assert tile.bar.value() == 1000, "never past the end"
tile.set("unknown"); assert not tile.bar.isVisible(), "no limit, no bar"

# ---- long names are shortened, not widened
label = widgets.ElidedLabel("Proyectos/2026/presupuesto-final-version-definitiva.xlsx")
label.resize(120, 20); label.show(); app.processEvents()
assert "…" in label.text() and len(label.text()) < len(label.full) and label.toolTip() == label.full

# ---- rows
rows = widgets.RowList(); rows.set_rows([widgets.Row("a"), widgets.Row("b", "sub", "1 KB", "arrow-up")])
assert rows.titles() == ["a", "b"]; rows.set_rows([widgets.Row("c")]); assert rows.titles() == ["c"]

# ---- status colors follow the theme
def palette(window):
    p = QPalette(); p.setColor(QPalette.ColorRole.Window, QColor(window)); app.setPalette(p)
palette("#eff0f1"); light = (theme.danger(), theme.ok()); palette("#31363b"); dark = (theme.danger(), theme.ok())
assert light != dark and theme.is_dark()
palette("#eff0f1")
pill = widgets.Pill(); pill.show_state("fine", "ok"); assert pill.text() == "fine" and pill.icon_name == "check"
assert theme.ok() in pill.label.styleSheet() and not pill.icon.pixmap().isNull()
pill.show_state("bad", "error"); assert pill.icon_name == "alert" and theme.danger() in pill.label.styleSheet()
pill.show_state("sending", "active", "arrow-up"); assert pill.icon_name == "arrow-up"
for name in ("check", "alert", "pause", "sync", "arrow-up", "arrow-down", "cloud", "x", "undo", "lock"):
    assert not widgets.icon_pixmap(name, 16, "#ff0000").isNull(), name

# ---- a button that carries a number
badge = widgets.BadgeButton("Errors…"); badge.show(); plain_width = badge.sizeHint().width(); plain = badge.grab().toImage()
badge.set_count(3); assert badge.text().startswith("Errors…") and badge.text() != "Errors…", "room is left for the number"
assert badge.sizeHint().width() > plain_width and badge.grab().toImage() != plain, "the number is drawn"
badge.set_count(150); assert badge.pill_text() == "99+"
badge.set_count(0); assert badge.text() == "Errors…" and badge.grab().toImage() == plain, "no errors, nothing extra"

# ---- the mounted drive panel
tmp = config.STATE_DIR
d = config.Drive(name="Google Drive", remote="gdrive:", mode="mount", local=tmp + "/m", web="https://drive.google.com")
for kind, name, size, back in (("uploaded", "a.docx", 100, 300), ("downloaded", "b.xlsx", 3000000, 3600), ("freed", "Drive", 5, 90000)):
    activity.record(d, kind, name, size)
with open(activity._path(d)) as f:
    lines = [json.loads(l) for l in f]
with mock.patch.object(mountpanel, "sd_show", return_value={"ActiveState": "active"}), \
     mock.patch.object(mountpanel.threading, "Thread"), mock.patch.object(mountpanel.os.path, "ismount", return_value=True):
    panel = mountpanel.MountPanel(d, None); panel.show()
    assert panel.s_history.count.text() == "3" and panel.history.titles() == ["Drive", "b.xlsx", "a.docx"], "newest first"
    assert panel.status.text() == t("mounted") and panel.status.icon_name == "check", panel.status.text()
    now = time.time()
    panel.on_cache(3_200_000, [(now, "Docs/x.pdf", 600_000, 1_200_000)])
    assert panel.files.titles() == ["Docs/x.pdf"] and panel.s_files.count.text() == "1"
    assert panel.t_cache.bar.isVisible() and panel.t_cache.bar.value() >= 5
    panel.on_account({"used": 120e9, "total": 2e12}); assert panel.t_acc.bar.isVisible() and 55 <= panel.t_acc.bar.value() <= 65
    panel.on_account(None); assert panel.t_acc.value.text() == t("offline") and not panel.t_acc.bar.isVisible()
    panel.on_cache(0, []); assert panel.files.titles() == [t("no_cached")] and panel.s_files.count.isHidden()
    # the rows name the file that changed, with the icon of its type, never the cloud
    activity.clear(d)
    for kind, name in (("uploaded", "Proyectos/2026/informe.docx"), ("downloaded", "fotos/viaje.JPG"), ("uploaded", "datos.xyz"),
                       ("freed", "Proyectos/Archivo"), ("freed", d.name)):
        activity.record(d, kind, name, 10)
    panel.history_key = None; panel.show_history()
    got = {r.title: r.icon_name for r in panel.history.rows}
    assert got == {"informe.docx": "document", "viaje.JPG": "image", "datos.xyz": "file", "Archivo": "folder",
                   t("act_freed_all"): "trash"}, got
    assert d.name not in got, "the name of the cloud is not shown as if it were a file"
    assert [r for r in panel.history.rows if r.title == "informe.docx"][0].findChildren(widgets.ElidedLabel)[0].toolTip() == "Proyectos/2026/informe.docx"
    clear = [b for b in panel.findChildren(QPushButton) if b.text() == t("clear_history")][0]
    clear.click(); assert panel.history.titles() == [t("no_activity")] and panel.s_history.count.isHidden()
    # the errors button says how many there have been, so nobody has to open it
    assert panel.error_buttons[0].count == 0 and panel.error_buttons[0].toolTip() == ""
    with open(d.log, "w") as f:
        f.write("2026/12/10 10:00:00 ERROR : a: Failed to copy: permission denied\n2026/12/10 10:01:00 ERROR : b: Failed to copy: error 404\n")
    panel.refresh()
    assert panel.error_buttons[0].count == 2 and "2" in panel.error_buttons[0].toolTip(), panel.error_buttons[0].count
    # a failure while refreshing is shown to the user, not only printed
    with mock.patch.object(mountpanel, "sd_show", side_effect=RuntimeError("boom")):
        panel.refresh()
    assert t("refresh_error") in panel.status.text() and panel.status.toolTip() == "boom"

# ---- the synced drive panel
sd = config.Drive(name="Proton", remote="proton:", mode="sync", local=tmp + "/p")
with mock.patch.object(syncpanel, "sd_show", return_value={"ActiveState": "inactive"}), mock.patch.object(syncpanel.threading, "Thread"):
    sp = syncpanel.SyncPanel(sd, None); sp.show()
    assert sp.v_last is sp.t_last.value and sp.changes.titles() == [t("no_changes")]
    for kind, direction in (("new", "down"), ("changed", "up"), ("deleted", "up")):
        row = syncpanel.SyncPanel.change_row("12:30", kind, direction, "f.txt")
        assert row.title == "f.txt"
    sp.set_compact(); assert sp.folder_card.isHidden() and sp.changes_section.isHidden() and sp.t_acc.isHidden()

# ---- the icon of each service follows the theme and the accent color
def theme_of(window, text, accent):
    pal = QPalette(); pal.setColor(QPalette.ColorRole.Window, QColor(window)); pal.setColor(QPalette.ColorRole.WindowText, QColor(text))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(accent)); app.setPalette(pal)
google = config.Drive(name="G", remote="g:", mode="mount", local=tmp + "/g", web="https://drive.google.com")
unknown = config.Drive(name="Zeta", remote="z:", mode="mount", local=tmp + "/z", web="https://example.org")
assert [widgets.cloud_icon_name(config.Drive(name="x", remote="x:", mode="mount", local=tmp + "/x", web=w)) for w in
        ("https://drive.google.com", "https://onedrive.live.com", "https://www.dropbox.com", "https://drive.proton.me", "")] \
       == ["googledrive", "onedrive", "dropbox", "protondrive", None]
theme_of("#eff0f1", "#232629", "#3daee9"); light_logo = widgets.drive_pixmap(google, 44).toImage()
theme_of("#31363b", "#eff0f1", "#e9803d"); dark_logo = widgets.drive_pixmap(google, 44).toImage()
assert light_logo != dark_logo, "another theme and accent, another color"
assert widgets.drive_pixmap(google, 18, tile=False).toImage().pixelColor(9, 9) != widgets.drive_pixmap(unknown, 18).toImage().pixelColor(9, 9)
assert not widgets.drive_pixmap(unknown, 44).isNull(), "a service with no icon gets its initial"
shown = widgets.DriveLogo(google, 44); before_logo = shown.pixmap().toImage()
theme_of("#eff0f1", "#232629", "#3daee9"); app.sendEvent(shown, QEvent(QEvent.Type.PaletteChange))
assert shown.pixmap().toImage() != before_logo, "the logo repaints when the theme changes"
palette("#eff0f1")

# ---- adding and changing clouds live in the settings, not in the panels
from cloudtray import settings
dialog = settings.SettingsDialog(None, [d, sd, config.Drive(name="Copy", remote="g:Folder/", mode="sync", local=tmp + "/c")])
labels = [b.text() for b in dialog.findChildren(QPushButton)]
assert labels.count(t("ds_button")) == 2, "one per cloud, none for an offline copy"
assert t("add_cloud") in labels
add = [b for b in dialog.findChildren(QPushButton) if b.text() == t("add_cloud")][0]
assert dialog.menu.count() == 4 and dialog.pages.count() == 4
dialog.menu.setCurrentRow(2); assert dialog.pages.currentIndex() == 2, "the sidebar chooses the page"
assert dialog.apply() in (True, False)
removers = [b for b in dialog.findChildren(QPushButton) if b.text() in (t("r_button_short"), t("r_button_offline"))]
assert [b.text() for b in removers] == [t("r_button_short"), t("r_button_short"), t("r_button_offline")], "every cloud can be removed here"
removers[1].click(); assert dialog.remove_requested.id == sd.id and dialog.result() == dialog.DialogCode.Accepted
dialog = settings.SettingsDialog(None, [d, sd])
add = [b for b in dialog.findChildren(QPushButton) if b.text() == t("add_cloud")][0]
add.click(); assert dialog.add_requested and dialog.result() == dialog.DialogCode.Accepted
for page in (panel, sp):
    shown = [b.text() for b in page.findChildren(QPushButton)]
    assert t("ds_button") not in shown, "the panel no longer carries a Settings link"
    assert t("r_button") not in shown and t("r_button_offline") not in shown, "nor a Remove button: that is in the settings"
head_buttons = [b.text().strip() for b in panel.s_history.findChildren(QPushButton)]  # the number leaves room after the text
assert head_buttons == [t("clear_history"), t("er_button")], "errors sit next to the history button: " + str(head_buttons)
assert t("er_button") in [b.text().strip() for b in sp.changes_section.findChildren(QPushButton)]

# ---- the whole window
with mock.patch.object(mountpanel, "sd_show", return_value={}), mock.patch.object(syncpanel, "sd_show", return_value={}), \
     mock.patch.object(mountpanel.threading, "Thread"), mock.patch.object(syncpanel.threading, "Thread"):
    win = window.Window([d, sd], QSystemTrayIcon(), on_added=lambda: None)
    win.show(); app.processEvents(); assert len(win.panels) == 2
    assert t("add_cloud") not in [b.text() for b in win.findChildren(QPushButton)], "adding is done from the settings"
    win.fit_screen(); app.processEvents()
    before = win.height()
    for s in win.panels[0].sections: s.head.setChecked(True)
    app.processEvents(); app.processEvents()
    assert win.height() > before, "opening the lists makes room for them"
    opened = win.height()
    for s in win.panels[0].sections: s.head.setChecked(False)
    app.processEvents(); app.processEvents()
    assert win.height() < opened and abs(win.height() - before) < 4, "closing them gives the room back"
# ---- the first screen follows the theme and does what it says
from cloudtray import welcome
added = []
first = welcome.WelcomeView(lambda: added.append(1)); first.show()
first.button.click(); assert added == [1]
with mock.patch.object(welcome.QDesktopServices, "openUrl") as opener:
    first.guide.click()
assert opener.call_args.args[0].toString() == welcome.GUIDE
theme_of("#eff0f1", "#232629", "#3daee9"); blue = first.logo.pixmap().toImage()
theme_of("#31363b", "#eff0f1", "#e9803d"); app.sendEvent(first, QEvent(QEvent.Type.PaletteChange))
assert first.logo.pixmap().toImage() != blue, "the cloud takes the accent color of the desktop"
assert "#1b5fd0" not in first.button.styleSheet(), "no fixed blue: the button takes the accent color"
palette("#eff0f1")

# ---- the About page is complete
from PyQt6.QtWidgets import QApplication as App
import cloudtray
about = settings.SettingsDialog(None, [])
assert not about.system_rows, "the versions are asked for only when the page is looked at"
about.menu.setCurrentRow(3)
shown = dict(about.system_rows)
assert shown["CloudTray"] == cloudtray.__version__ and {"rclone", "Python", "Interface", "System", "Desktop"} <= set(shown)
opened = []
with mock.patch.object(settings.QDesktopServices, "openUrl", side_effect=lambda url: opened.append(url.toString())):
    links = [b for b in about.findChildren(QPushButton) if b.text() == t("ab_open")]
    assert len(links) == 4, "project, issues, star and license"
    for b in links: b.click()
assert opened[0] == cloudtray.URL and opened[1].endswith("/issues") and opened[3].endswith("/LICENSE"), opened
about.copy_info.click()
copied = App.clipboard().text()
assert copied.startswith("CloudTray: ") and "Python: " in copied and config.HOME not in copied, copied
assert about.copy_info.text() == t("ab_copied"), "it says it did"
assert any(t("ab_disclaimer") in l.text() for l in about.findChildren(QLabel)), "the independence notice is there"

# ---- the window carries out what the settings asked for
from PyQt6.QtWidgets import QDialog
asked = []
class Stub:
    DialogCode = QDialog.DialogCode
    again = False
    def __init__(self, parent, drives): self.remove_requested, self.add_requested, self.reload = sd, False, Stub.again
    def exec(self): return QDialog.DialogCode.Accepted
    def apply(self): return False
reloaded = []
win.on_added = lambda: reloaded.append(1)
win.panels[1].remove_cloud = lambda: asked.append("remove") or True
with mock.patch.object(window, "SettingsDialog", Stub): win.open_settings()
assert asked == ["remove"] and not reloaded, "a removal that starts reloads by itself when it ends"
win.panels[1].remove_cloud = lambda: asked.append("cancelled") or False
Stub.again = True
with mock.patch.object(window, "SettingsDialog", Stub): win.open_settings()
assert asked[-1] == "cancelled" and reloaded, "a cancelled removal still reloads for what else changed"

# ---- buttons answer to the pointer, the press, the keyboard and being disabled
for kind in ("primary", "secondary", "link", "danger"):
    button = widgets.styled(QPushButton("Go"), kind); button.show()
    rest = button.styleSheet()
    app.sendEvent(button, QEvent(QEvent.Type.Enter)); hover = button.styleSheet()
    QTest.mousePress(button, Qt.MouseButton.LeftButton); pressed = button.styleSheet()
    QTest.mouseRelease(button, Qt.MouseButton.LeftButton)
    app.sendEvent(button, QEvent(QEvent.Type.Leave)); back = button.styleSheet()
    assert len({rest, hover, pressed}) == 3, kind + ": resting, hovered and pressed look different"
    assert back == rest, kind + ": it settles back when the pointer leaves"
    app.sendEvent(button, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.MouseFocusReason)); assert "2px" not in button.styleSheet(), "a click shows no focus ring"
    app.sendEvent(button, QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.MouseFocusReason))
    app.sendEvent(button, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason)); assert "2px solid" in button.styleSheet(), kind + ": keyboard focus shows a ring"
    app.sendEvent(button, QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.TabFocusReason)); assert button.styleSheet() == rest
    button.setEnabled(False); assert button.styleSheet() != rest, kind + ": looks disabled"
card_tile = widgets.StatTile("x"); card_tile.show(); calm = card_tile.styleSheet()
app.sendEvent(card_tile, QEvent(QEvent.Type.Enter)); assert card_tile.styleSheet() != calm, "cards warm up under the pointer"
row = widgets.Row("r"); row.show(); calm = row.styleSheet()
app.sendEvent(row, QEvent(QEvent.Type.Enter)); assert row.styleSheet() != calm, "rows light up under the pointer"

# ---- motion: sections slide and bars fill, and everything ends in the right place
def wait_for(check, seconds=3):
    end = time.time() + seconds
    while time.time() < end and not check():
        QTest.qWait(15)
    return check()
widgets.ANIMATIONS = True
slide_body = QWidget(); slide_body.setFixedHeight(120)
slider = widgets.Section("slide", "Slide", slide_body); host = QWidget(); QVBoxLayout(host).addWidget(slider); host.show(); app.processEvents()
heard = []; slider.toggled.connect(lambda: heard.append(1))
slider.head.setChecked(True)
assert slider.snap.isVisible() and slider.snap.height() < 120 and not slide_body.isVisible(), "a picture grows; the real list is not squeezed"
assert wait_for(lambda: heard and slide_body.isVisible()) and not slider.snap.isVisible() and len(heard) == 1
assert slide_body.height() == 120, "the real content is back at its own size"
slider.head.setChecked(False)
assert slider.snap.isVisible() and not slide_body.isVisible() and slider.snap.height() > 60, "it shrinks from its full height"
assert wait_for(lambda: len(heard) == 2) and not slide_body.isVisible() and not slider.snap.isVisible(), "closed at the end"
slider.head.setChecked(True); QTest.qWait(60); slider.head.setChecked(False)   # changing its mind half way
assert wait_for(lambda: not slide_body.isVisible() and not slider.snap.isVisible() and len(heard) >= 3)
slider.head.setChecked(True)
assert wait_for(lambda: slide_body.isVisible() and not slider.snap.isVisible()) and slide_body.height() == 120
fill = widgets.StatTile("fill"); fill.show(); app.processEvents()
fill.set("half", 0.5); assert fill.bar.value() < 500
assert wait_for(lambda: fill.bar.value() == 500), "the bar fills up to its figure"
widgets.ANIMATIONS = False
print("ok")
'''


class PanelTests(unittest.TestCase):
    def test_panels_build_follow_the_data_and_the_theme(self):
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
