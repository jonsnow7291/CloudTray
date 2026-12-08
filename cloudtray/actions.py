"""Actions triggered from the file manager (`cloudtray action ...`)."""
import glob
import os
import shutil
import subprocess
import sys

import json

from . import activity, config, folders
from .config import Drive
from .i18n import t
from .util import human_size


def drive_for(path, drives):
    """Return (drive, relative parts) for the drive whose local folder contains `path`."""
    path = os.path.abspath(path)
    best = None
    for d in drives:
        local = os.path.abspath(d.local)
        if path == local or path.startswith(local + os.sep):
            if best is None or len(local) > len(os.path.abspath(best.local)):
                best = d
    if best is None:
        return None, []
    rel = os.path.relpath(path, os.path.abspath(best.local))
    return best, ([] if rel == "." else rel.split(os.sep))


def notify(title, body="", critical=False):
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "-a", "CloudTray", "-i", "folder-cloud",
                        "-u", "critical" if critical else "normal", title, body])
    else:
        print(f"{title}: {body}", file=sys.stderr)


def confirm(title, text):
    for cmd in (["kdialog", "--title", title, "--yesno", text],
                ["zenity", "--question", "--title", title, "--text", text, "--width", "420"]):
        if shutil.which(cmd[0]):
            return subprocess.run(cmd).returncode == 0
    return False


def _open_files():
    """Paths currently open by any process of this user."""
    found = set()
    for fd in glob.glob("/proc/[0-9]*/fd/*"):
        try:
            found.add(os.readlink(fd))
        except OSError:
            pass
    return found


def evict(d, rel):
    """Drop a file or folder of a mount from rclone's cache. The cloud copy is not touched.

    Files that are open or still waiting to be uploaded are kept. Returns (freed bytes, kept files).
    """
    freed = kept = 0
    in_use = _open_files()
    name = d.remote.rstrip(":")
    for meta_root in glob.glob(f"{config.RCLONE_CACHE}/vfsMeta/{glob.escape(name)}{{*"):
        data_root = f"{config.RCLONE_CACHE}/vfs/{os.path.basename(meta_root)}"
        top = os.path.join(meta_root, *rel)
        if os.path.isfile(top):
            metas = [top]
        else:
            metas = [os.path.join(r, f) for r, _dirs, fs in os.walk(top) for f in fs]
        for meta in metas:
            sub_path = os.path.relpath(meta, meta_root)
            data = os.path.join(data_root, sub_path)
            try:
                with open(meta) as f:
                    dirty = json.load(f).get("Dirty", True)
            except (OSError, ValueError):
                dirty = True  # unreadable: assume it has changes that are not in the cloud yet
            if dirty or os.path.join(d.local, sub_path) in in_use:
                kept += 1
                continue
            try:
                freed += os.stat(data).st_blocks * 512
                os.remove(data)
            except FileNotFoundError:
                pass
            os.remove(meta)
        # empty metadata folders would still be shown as "partially downloaded"
        for root, _dirs, _files in os.walk(top, topdown=False):
            if root != meta_root and not os.listdir(root):
                os.rmdir(root)
    return freed, kept


def free(paths, drives, assume_yes=False):
    for path in paths:
        d, rel = drive_for(path, drives)
        if d is None:
            notify("CloudTray", t("a_not_managed", path=path), critical=True)
            continue
        if d.mode == "mount":
            freed, kept = evict(d, rel)
            activity.record(d, "freed", "/".join(rel) or d.name, freed)
            body = t("a_freed", size=human_size(freed))
            if kept:
                body += " " + t("a_kept", n=kept)
            notify(d.name, body)
            continue
        if len(rel) != 1:
            notify(d.name, t("a_top_level"), critical=True)
            continue
        folder = rel[0]
        size = sum(os.path.getsize(os.path.join(r, f)) for r, _d, fs in os.walk(path) for f in fs
                   if os.path.exists(os.path.join(r, f)))
        if not assume_yes and not confirm(d.name, t("q_release", folder=folder, size=human_size(size))):
            continue
        notify(d.name, t("a_working", folder=folder))
        try:
            folders.run(d, "release", folder, say=lambda m: None)
            notify(d.name, t("f_released", folder=folder))
        except folders.FolderError as e:
            notify(d.name, str(e), critical=True)


def download(paths, drives):
    """Read files through the mount so rclone stores them in its cache."""
    for path in paths:
        d, _rel = drive_for(path, drives)
        if d is None:
            notify("CloudTray", t("a_not_managed", path=path), critical=True)
            continue
        if d.mode != "mount":
            notify(d.name, t("a_already_local"))
            continue
        files = []
        if os.path.isdir(path):
            for root, _dirs, names in os.walk(path):
                files += [os.path.join(root, n) for n in names]
        else:
            files.append(path)
        total = sum(os.path.getsize(f) for f in files if os.path.exists(f))
        if total > d.cache_bytes:
            notify(d.name, t("a_too_big", size=human_size(total), limit=human_size(d.cache_bytes)), critical=True)
            continue
        notify(d.name, t("a_downloading", n=len(files), size=human_size(total)))
        for f in files:
            try:
                with open(f, "rb") as fh:
                    while fh.read(4 * 1024 * 1024):
                        pass
            except OSError:
                pass
        activity.record(d, "downloaded", "/".join(_rel) or d.name, total)
        notify(d.name, t("a_downloaded", n=len(files)))


def show(paths, drives):
    from . import ipc
    drive = None
    for p in paths:
        drive, _ = drive_for(p, drives)
        if drive:
            break
    msg = f"show:{drive.id}" if drive else "show"
    if not ipc.send(msg):
        subprocess.Popen([sys.executable, "-m", "cloudtray"], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run(action, paths, assume_yes=False):
    drives = config.load()
    if action == "free":
        free(paths, drives, assume_yes)
    elif action == "download":
        download(paths, drives)
    elif action == "show":
        show(paths, drives)
    else:
        raise SystemExit(f"unknown action {action!r}")


__all__ = ["run", "drive_for", "Drive"]
