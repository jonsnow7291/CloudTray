"""Dolphin / KDE service menu ("CloudTray" submenu in the context menu)."""
import json
import os
import shlex
import shutil
import sys

from .config import HOME, STATE_DIR

MENU_DIR = f"{HOME}/.local/share/kio/servicemenus"
MENU_FILE = f"{MENU_DIR}/cloudtray.desktop"
ICON = os.path.join(os.path.dirname(__file__), "assets", "cloudtray.svg")


def render():
    base = shlex.join([sys.executable, "-m", "cloudtray"])
    return f"""[Desktop Entry]
Type=Service
Name=CloudTray
Icon=cloudtray
MimeType=inode/directory;application/octet-stream;
X-KDE-Submenu=CloudTray
X-KDE-Priority=TopLevel
Actions=cloudtray-show;cloudtray-free;cloudtray-download

[Desktop Action cloudtray-free]
Name=Free up space (keep only in the cloud)
Name[es]=Liberar espacio (dejar solo en la nube)
Icon=edit-clear-all
Exec={base} action free %F

[Desktop Action cloudtray-download]
Name=Download now (keep in cache)
Name[es]=Descargar ahora (mantener en caché)
Icon=download
Exec={base} action download %F

[Desktop Action cloudtray-show]
Name=Open in CloudTray
Name[es]=Abrir en CloudTray
Icon=cloudtray
Exec={base} action show %F
"""


OVERLAY_FILE = f"{STATE_DIR}/overlay.json"
EMBLEM_DIR = f"{HOME}/.local/share/icons/hicolor/scalable/emblems"


def write_overlay_map(drives):
    """Tell the Dolphin overlay plugin which folders are rclone mounts."""
    mounts = [{"local": d.local, "remote": d.remote.rstrip(":")} for d in drives if d.mode == "mount"]
    os.makedirs(os.path.dirname(OVERLAY_FILE), exist_ok=True)
    with open(OVERLAY_FILE, "w") as f:
        json.dump({"mounts": mounts}, f)


def install_emblems():
    src = os.path.join(os.path.dirname(__file__), "assets", "emblems")
    os.makedirs(EMBLEM_DIR, exist_ok=True)
    for name in os.listdir(src):
        shutil.copy(os.path.join(src, name), os.path.join(EMBLEM_DIR, name))


def install():
    os.makedirs(MENU_DIR, exist_ok=True)
    with open(MENU_FILE, "w") as f:
        f.write(render())
    os.chmod(MENU_FILE, 0o755)  # KDE only trusts user service menus that are executable
    from . import config
    install_emblems()
    write_overlay_map(config.load())
    return MENU_FILE


def uninstall():
    if os.path.exists(MENU_FILE):
        os.remove(MENU_FILE)
        return True
    return False
