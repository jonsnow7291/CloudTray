"""Regenerates the screenshots of the panels in docs/img with sample data (nothing of your own clouds is used).

    python tools/screenshots.py

It draws the real windows off screen with the Breeze style and a light and a dark palette, so it works the same on
any machine and never opens a window."""
import json
import os
import sys
import tempfile
import time
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "docs", "img")
TMP = tempfile.mkdtemp(prefix="cloudtray-shots-")
os.environ.update(QT_QPA_PLATFORM="offscreen", CLOUDTRAY_STATE_DIR=f"{TMP}/state", CLOUDTRAY_CONFIG_DIR=f"{TMP}/config",
                  CLOUDTRAY_CACHE_DIR=f"{TMP}/cache", CLOUDTRAY_NO_ANIMATION="1", LC_ALL="es_CO.UTF-8")
sys.path.insert(0, ROOT)

from PyQt6.QtCore import QRect, Qt  # noqa: E402
from PyQt6.QtGui import QColor, QPainter, QPalette, QPixmap  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon  # noqa: E402

app = QApplication([])
app.setStyle("Breeze")

from cloudtray import activity, backup, backupview, config, i18n, mountpanel, settings, syncpanel, trayicon, window  # noqa: E402

i18n._TABLE = i18n.ES

LIGHT = dict(Window="#eff0f1", WindowText="#232629", Base="#fcfcfc", AlternateBase="#f7f7f7", Text="#232629", Button="#eff0f1",
             ButtonText="#232629", Mid="#bdc3c7", Midlight="#e3e5e7", Highlight="#3daee9", HighlightedText="#ffffff",
             PlaceholderText="#6c7378", Link="#2980b9")
DARK = dict(Window="#2a2e32", WindowText="#fcfcfc", Base="#1b1e20", AlternateBase="#232629", Text="#fcfcfc", Button="#31363b",
            ButtonText="#fcfcfc", Mid="#4d5359", Midlight="#3a4046", Highlight="#e9803d", HighlightedText="#1b1e20",
            PlaceholderText="#9aa5ae", Link="#e9803d")


def palette(colors):
    p = QPalette()
    for role, color in colors.items():
        p.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    app.setPalette(p)


def settle():
    """Let Qt finish placing everything (lists size themselves after the first pass)."""
    for _ in range(4):
        app.processEvents()
        QTest.qWait(40)


def save(widget, name):
    widget.show()
    settle()
    widget.grab().save(os.path.join(OUT, name))
    print("wrote", name)


def sample_drives():
    return [config.Drive(name="Google Drive", remote="gdrive:", mode="mount", local="~/GoogleDrive",
                         web="https://drive.google.com", note="(incluye Gmail y Fotos)"),
            config.Drive(name="Proton Drive", remote="proton:", mode="sync", local="~/ProtonDrive",
                         web="https://drive.proton.me")]


def fill(win, drives):
    """The sample activity and cache of the mount, and a few lines of change for the sync."""
    now = time.time()
    rows = (("restored", "Presupuesto.xlsx", 84_000, 1200), ("freed", "Videos/Clase 3.mp4", 610_000_000, 2900),
            ("uploaded", "Notas de reunión.docx", 18_000, 5100), ("downloaded", "Informe anual.pdf", 2_400_000, 7000))
    os.makedirs(config.STATE_DIR, exist_ok=True)
    with open(activity._path(drives[0]), "w") as f:
        for kind, name, size, back in rows:
            f.write(json.dumps({"time": now - back, "kind": kind, "name": name, "size": size}) + "\n")
    panel = win.panels[0]
    panel.history_key = None
    panel.show_history()
    panel.on_cache(155_600_000, [(now, "Presupuesto.xlsx", 84_000, 84_000), (now, "Videos/Clase 4.mp4", 150_000_000, 480_000_000),
                                 (now, "Fotos/Viaje al mar.jpg", 3_100_000, 3_100_000), (now, "Informe anual.pdf", 2_400_000, 2_400_000)])
    panel.on_account({"used": 38e9, "total": 200e9})
    for section in panel.sections:
        section.head.setChecked(True)
    sync = win.panels[1]
    sync.t_acc.set("12,0 GB usados de 50,0 GB", 0.24)
    sync.v_last.setText(time.strftime("%H:%M", time.localtime(now - 600)) + "  (hace 10 min)")
    sync.v_local.setText("9,4 GB  ·  3.120 archivos")
    sync.on_folders({"Documentos": 4_200_000_000, "Fotos": 12_000_000_000, "Notas": 80_000_000, "Universidad": 2_100_000_000})
    sync.changes.set_rows([sync.change_row("21:42", "new", "up", "Notas/idea para el viaje.md"),
                           sync.change_row("21:31", "changed", "down", "Documentos/Contrato.pdf"),
                           sync.change_row("20:58", "deleted", "up", "Fotos/borrosa.jpg")])
    sync.changes_section.set_count(3)
    sync.changes_section.head.setChecked(True)


def make_window(drives):
    return window.Window(drives, QSystemTrayIcon(), on_added=lambda: None)


def patches():
    now = int(time.time())
    jobs = [backup.Backup(id="docs", source=config.HOME + "/Documentos/Tesis", remote="gdrive:"),
            backup.Backup(id="fotos", source=config.HOME + "/Imágenes/Fotos", remote="gdrive:", encrypted=True)]
    props = {"cloudtray-backup-docs.service": {"ActiveState": "inactive", "ExecMainExitTimestamp": f"@{now - 7500}",
                                               "ExecMainStatus": "0"},
             "cloudtray-backup-fotos.service": {"ActiveState": "activating"}}
    return [mock.patch.object(mountpanel, "sd_show", return_value={"ActiveState": "active"}),
            mock.patch.object(syncpanel, "sd_show", return_value={}),
            mock.patch.object(mountpanel.os.path, "ismount", return_value=True),
            mock.patch.object(mountpanel.threading, "Thread"), mock.patch.object(syncpanel.threading, "Thread"),
            mock.patch.object(backup, "load", return_value=jobs),
            mock.patch.object(backupview, "sd_show", side_effect=lambda unit, *a: props[unit]),
            mock.patch.object(backupview.instant, "InstantSync"),
            mock.patch.object(backupview.instant, "enabled", return_value=False)]


class Screen:
    """A tall screen, so the windows are drawn at their natural height."""

    def availableGeometry(self):
        return QRect(0, 0, 1920, 1600)


def main():
    os.makedirs(OUT, exist_ok=True)
    for p in patches() + [mock.patch.object(window.Window, "screen", lambda self: Screen())]:
        p.start()
    drives = sample_drives()
    for theme_name, colors, suffix in (("light", LIGHT, ""), ("dark", DARK, "-oscuro")):
        palette(colors)
        win = make_window(drives)
        fill(win, drives)
        win.resize(540, 600)
        win.show()
        settle()
        win.fit_screen()
        settle()
        save(win, f"panel{suffix}.png")
        if not suffix:
            win.tabs.setCurrentIndex(win.tabs.count() - 1)  # Backups
            settle()
            win.fit_screen()
            settle()
            save(win, "respaldos.png")
            win.tabs.setCurrentIndex(1)  # the synced cloud
            settle()
            win.fit_screen()
            settle()
            save(win, "sincronizada.png")
            box = settings.SettingsDialog(None, drives)
            box.resize(720, 360)
            save(box, "ajustes.png")
            tray_strip()
            tray_menu(win)
            welcome()
        win.close()


def welcome():
    """The first screen, with no cloud yet."""
    win = make_window([])
    win.resize(540, 480)
    save(win, "bienvenida.png")
    win.close()


def tray_strip():
    """The four states of the tray icon on a panel-like bar."""
    size, gap = 48, 22
    bar = QPixmap(4 * size + 5 * gap, size + 2 * gap)
    bar.fill(QColor("#232629"))
    painter = QPainter(bar)
    for n, kind in enumerate(("ok", "active", "paused", "error")):
        painter.drawPixmap(gap + n * (size + gap), gap, trayicon.pixmap(kind, size))
    painter.end()
    bar.save(os.path.join(OUT, "bandeja-estados.png"))
    print("wrote bandeja-estados.png")


def tray_menu(win):
    menu = window.build_tray_menu(win, lambda: None, lambda: None)
    menu.setStyleSheet("")
    menu.ensurePolished()
    menu.resize(menu.sizeHint())
    menu.show()
    app.processEvents()
    menu.grab().save(os.path.join(OUT, "bandeja-menu.png"))
    menu.hide()
    print("wrote bandeja-menu.png")


if __name__ == "__main__":
    main()
