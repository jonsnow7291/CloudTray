"""Actions triggered from the file manager (`cloudtray action ...`)."""
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import time

import json

from . import activity, config, downloads, errors, folders, ipc, offline, removal
from .config import Drive
from .i18n import t
from .util import human_size, vfs_dirs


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


class Progress:
    """One notification with a progress bar that is updated in place."""

    def __init__(self, title):
        self.title, self.id = title, None

    def show(self, pct, text, final=False):
        self.id = downloads.notify(self.title, text, pct, self.id, final=final)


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
    for meta_root in vfs_dirs(config.RCLONE_CACHE, "vfsMeta", name):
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


def _release_offline(d, rel, drives, assume_yes):
    """Freeing something also ends keeping it offline. Returns False if the user declines or it fails."""
    copies = offline.affected_by(d, rel, drives)
    if not copies:
        return True
    wanted = d.remote + "/".join(rel)
    if len(copies) == 1 and wanted.startswith(copies[0].remote) and wanted[len(copies[0].remote):]:
        return _exclude_from_offline(d, copies[0], wanted[len(copies[0].remote):], assume_yes)
    names = ", ".join(c.remote[len(c.base_remote):].strip("/") for c in copies)
    if not assume_yes and not confirm(d.name, t("q_release_offline", names=names)):
        return False
    try:
        for copy in copies:
            offline.release(copy, _rclone)
    except (removal.RemovalError, OSError) as e:
        notify(d.name, errors.explain(e), critical=True)
        return False
    finally:
        ipc.send("reload")  # the tray drops the removed copies
    return True


def _exclude_from_offline(d, copy, inner, assume_yes):
    """Only one item inside an offline folder: take that one out and keep the rest."""
    if not os.path.exists(os.path.join(copy.local, inner)):
        return True  # it is not in the copy: only the cache is left to free
    if not assume_yes and not confirm(d.name, t("q_exclude", name=inner)):
        return False
    try:
        offline.exclude(copy, inner, _rclone)
    except (removal.RemovalError, OSError) as e:
        notify(d.name, errors.explain(e), critical=True)
        return False
    return True


def make_offline(paths, drives, assume_yes=False):
    d, rel = drive_for(paths[0], drives)
    if d is None or d.mode != "mount" or not rel:
        notify("CloudTray", t("a_not_managed", path=paths[0]), critical=True)
        return
    if any(ord(c) < 32 or ord(c) == 127 for c in "".join(rel)):
        notify(d.name, t("o_bad_name"), critical=True)
        return
    wanted = d.remote + "/".join(rel)
    for copy in offline.affected_by(d, rel, drives):
        inner = wanted[len(copy.remote):] if wanted.startswith(copy.remote) else ""
        if inner and offline.excluded_rules(copy, inner):
            try:
                offline.include(copy, inner)
                notify(d.name, t("o_done", path=os.path.join(copy.local, inner)))
            except (removal.RemovalError, OSError) as e:
                notify(d.name, errors.explain(e), critical=True)
            return
    if not os.path.isdir(paths[0]):
        notify(d.name, t("o_folders_only"), critical=True)
    elif assume_yes or confirm(d.name, t("q_offline", name=rel[-1], path=offline.entry_for(d, rel)["local"])):
        offline.keep(d, rel, notify, Progress(d.name), _rclone)


def free(paths, drives, assume_yes=False):
    for path in paths:
        d, rel = drive_for(path, drives)
        if d is None:
            notify("CloudTray", t("a_not_managed", path=path), critical=True)
            continue
        if d.mode == "mount":
            if not _release_offline(d, rel, drives, assume_yes):
                continue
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
            notify(d.name, errors.explain(e), critical=True)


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
        bar = Progress(d.name)
        bar.show(0, t("a_downloading", n=len(files), size=human_size(total)))
        done, started, shown = 0, time.monotonic(), 0.0
        for f in files:
            try:
                with open(f, "rb") as fh:
                    while chunk := fh.read(1024 * 1024):
                        done += len(chunk)
                        now = time.monotonic()
                        if total and now - shown >= 1:
                            shown = now
                            speed = done / max(now - started, 0.001)
                            row = dict(bytes=done, size=total, speed=speed, eta=max(total - done, 0) / speed)
                            bar.show(min(99, done * 100 // total), downloads.describe(row))
            except OSError:
                pass
        bar.show(100, t("a_downloaded", n=len(files)), final=True)
        activity.record(d, "downloaded", "/".join(_rel) or d.name, total)


def _rclone(d, *args):
    return subprocess.run(["rclone", *args, *d.rclone_flags], capture_output=True, text=True, timeout=600)


def convert(paths, drives, replace=False, assume_yes=False):
    """Save a native Google document as a real Office file, so it can be edited and synced.

    With `replace`, the original goes to the Drive trash (only after the new file is verified) and the new
    file takes its name.
    """
    for path in paths:
        d, rel = drive_for(path, drives)
        if d is None or d.mode != "mount" or not rel:
            notify("CloudTray", t("a_not_managed", path=path), critical=True)
            continue
        source = d.remote + "/".join(rel)
        if _remote_size(d, source) != -1:  # unknown size is how Google documents show up
            notify(d.name, t("a_not_gdoc", name=rel[-1]), critical=True)
            continue
        stem, ext = os.path.splitext(rel[-1])
        name = f"{stem} ({t('editable')}){ext}"
        # when replacing, upload under a provisional name that cannot clash with an earlier editable copy
        upload = f"{stem} (cloudtray-{os.getpid()}){ext}" if replace else name
        target = d.remote + "/".join(rel[:-1] + [upload])
        if not replace and os.path.exists(os.path.join(os.path.dirname(path), name)):
            notify(d.name, t("a_exists", name=name), critical=True)
            continue
        owner, me = _owner(d, source), _my_account(d)
        foreign = bool(owner and me and owner != me)
        if foreign and replace:
            # only the owner can send it to the trash: offer a copy instead of failing at the end
            if not assume_yes and not confirm(d.name, t("q_foreign", name=rel[-1], owner=owner)):
                continue
            convert([path], drives)
            continue
        if replace and not assume_yes:
            text = t("q_replace", name=rel[-1])
            if owner and not me:
                text = t("owner_line", owner=owner) + "\n\n" + text
            if not confirm(d.name, text):
                continue
        bar, steps = Progress(d.name), 4 if replace else 2

        def step(n, key):
            text = t("a_step", n=n, total=steps, what=t(key))
            bar.show((n - 1) * 100 // steps, f"{rel[-1]}\n{text}")

        step(1, "s_export")
        with tempfile.TemporaryDirectory() as tmp:
            local = os.path.join(tmp, "doc" + ext)
            result = _rclone(d, "copyto", source, local)
            if result.returncode == 0:
                size = os.path.getsize(local)
                step(2, "s_upload")
                result = _rclone(d, "copyto", "--ignore-existing", local, target)
        if result.returncode != 0:
            bar.show(100, t("s_failed"), final=True)
            _notify_error(d, result)
            continue
        _my_account(d, target)
        if replace:
            step(3, "s_verify")
            if size <= 0 or _remote_size(d, target) != size:
                bar.show(100, t("s_failed"), final=True)
                notify(d.name, t("a_not_verified", name=upload), critical=True)
                continue
            step(4, "s_swap")
            result = _rclone(d, "deletefile", "--drive-use-trash=true", source)
            if result.returncode != 0:
                # typically a document owned by someone else: keep both, with a readable name
                _rclone(d, "moveto", "--ignore-existing", target, d.remote + "/".join(rel[:-1] + [name]))
                downloads.rc_call(d.rc_socket, "vfs/refresh",
                                  {"dir": "/".join(rel[:-1])} if rel[:-1] else {}, timeout=30)
                bar.show(100, t("s_failed"), final=True)
                notify(d.name, t("a_kept_both", name=rel[-1], copy=name), critical=True)
                continue
            result = _rclone(d, "moveto", target, source)
            if result.returncode != 0:
                bar.show(100, t("s_failed"), final=True)
                _notify_error(d, result)
                continue
            name = rel[-1]
        downloads.rc_call(d.rc_socket, "vfs/refresh", {"dir": "/".join(rel[:-1])} if rel[:-1] else {}, timeout=30)
        activity.record(d, "uploaded", name, size)
        text = t("a_replaced" if replace else "a_converted", name=name)
        me = _my_account(d)
        if not replace and owner and me and owner != me:
            text += " " + t("a_foreign", owner=owner)
        bar.show(100, text, final=True)


def _owner(d, remote_path):
    """Email of the owner of a Drive file, or "" if it cannot be known."""
    info = _rclone(d, "lsjson", "--stat", "-M", "--drive-metadata-owner", "read", remote_path)
    try:
        return json.loads(info.stdout)["Metadata"]["owner"] if info.returncode == 0 else ""
    except (ValueError, KeyError, TypeError):
        return ""


def _my_account(d, own_file=None):
    """The account of this drive, learnt from a file we uploaded ourselves and remembered."""
    path = f"{config.STATE_DIR}/{d.id}.account"
    if own_file:
        me = _owner(d, own_file)
        if me:
            os.makedirs(config.STATE_DIR, exist_ok=True)
            with open(path, "w") as f:
                f.write(me)
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""


def foreign_file(d):
    return f"{config.STATE_DIR}/{d.id}.foreign.json"


def scan_foreign(d):
    """List the Google documents owned by someone else, so the file manager menu can offer only a copy."""
    me = _my_account(d)
    if not me:
        return  # not known yet: convert() still checks the owner before replacing
    result = _rclone(d, "lsjson", "-R", "--files-only", "--fast-list", "-M", "--drive-metadata-owner", "read",
                     "--include", "*.{docx,xlsx,pptx}", d.remote)
    if result.returncode != 0:
        return
    try:
        paths = [os.path.join(d.local, f["Path"]) for f in json.loads(result.stdout)
                 if f["Size"] < 0 and (f.get("Metadata") or {}).get("owner", me) != me]
    except (ValueError, KeyError, TypeError):
        return
    os.makedirs(config.STATE_DIR, exist_ok=True)
    with open(foreign_file(d), "w") as f:
        json.dump(paths, f)


def _remote_size(d, remote_path):
    info = _rclone(d, "lsjson", "--stat", remote_path)
    try:
        return json.loads(info.stdout)["Size"] if info.returncode == 0 else None
    except (ValueError, KeyError, TypeError):
        return None


def _notify_error(d, result):
    notify(d.name, errors.explain((result.stderr.strip().splitlines() or ["rclone error"])[-1]), critical=True)


def copy_to_clipboard(text):
    for cmd in (["wl-copy", text], ["qdbus6", "org.kde.klipper", "/klipper", "setClipboardContents", text],
                ["xclip", "-selection", "clipboard"]):
        if shutil.which(cmd[0]):
            stdin = text if cmd[0] == "xclip" else None
            if subprocess.run(cmd, input=stdin, text=True, stdout=subprocess.DEVNULL).returncode == 0:
                return True
    return False


def _web_link(d, rel):
    """Address of an item on the Drive website. Does not change who can open it."""
    if "drive.google" not in d.web:
        return ""
    result = _rclone(d, "lsjson", d.remote + "/".join(rel[:-1]))
    try:
        ident = next(e["ID"] for e in json.loads(result.stdout) if e["Name"] == rel[-1])
    except (ValueError, KeyError, TypeError, StopIteration):
        return ""
    return f"https://drive.google.com/open?id={ident}"


def view_on_web(paths, drives):
    """Open one file or folder of a mount in the browser."""
    d, rel = drive_for(paths[0], drives)
    if d is None or d.mode != "mount" or not rel:
        notify("CloudTray", t("a_not_managed", path=paths[0]), critical=True)
        return
    url = _web_link(d, rel)
    if url:
        subprocess.Popen(["xdg-open", url], start_new_session=True)
    else:
        notify(d.name, t("a_no_link", name=rel[-1]), critical=True)


def link(paths, drives, public=False, assume_yes=False):
    """Put the link of one file or folder on the clipboard.

    With `public`, first lets anyone who has the link read it.
    """
    d, rel = drive_for(paths[0], drives)
    if d is None or d.mode != "mount" or not rel:
        notify("CloudTray", t("a_not_managed", path=paths[0]), critical=True)
        return
    if public:
        if not assume_yes and not confirm(d.name, t("q_public", name=rel[-1])):
            return
        result = _rclone(d, "link", d.remote + "/".join(rel))
        url = result.stdout.strip() if result.returncode == 0 else ""
        if not url:
            _notify_error(d, result)
            return
    else:
        url = _web_link(d, rel)
        if not url:
            notify(d.name, t("a_no_link", name=rel[-1]), critical=True)
            return
    if copy_to_clipboard(url):
        notify(d.name, t("a_link_public" if public else "a_link_private", name=rel[-1]))
    else:
        notify(d.name, url)


def open_offline(paths, drives):
    """Open the always-local copy of an item of a mount."""
    d, rel = drive_for(paths[0], drives)
    if d is not None and d.mode == "mount" and rel:
        wanted = d.remote + "/".join(rel)
        for copy in drives:
            if offline.parent_of(copy, drives) is d and (wanted + "/").startswith(copy.remote):
                target = os.path.join(copy.local, wanted[len(copy.remote):])
                if os.path.exists(target):
                    subprocess.Popen(["xdg-open", target], start_new_session=True)
                    return
    notify("CloudTray", t("o_missing", name=os.path.basename(paths[0])), critical=True)


def _ask_destination(folder, mounts):
    from PyQt6.QtWidgets import QApplication

    from .backupdialog import BackupDialog
    app = QApplication.instance() or QApplication(["cloudtray"])
    app.setDesktopFileName("cloudtray")
    return BackupDialog.ask(folder, mounts)


def back_up(paths, drives, assume_yes=False):
    """From the file manager: back up a new folder, or run the backup of one that has it."""
    from . import backup
    folder = os.path.realpath(paths[0])
    job = next((b for b in backup.load() if b.source == folder), None)
    if job is None:
        mounts = [d for d in drives if d.mode == "mount"]
        if not mounts:
            notify("CloudTray", t("b_no_cloud"), critical=True)
            return
        try:
            backup.check_source(folder, drives)
            chosen = (mounts[0], "", None) if assume_yes else _ask_destination(folder, mounts)
            if chosen is None:
                return
            job = backup.add(folder, chosen[0].remote, drives, folder=chosen[1], password=chosen[2])
        except backup.BackupError as e:
            notify("CloudTray", errors.explain(e), critical=True)
            return
    first = not os.path.exists(job.done_flag)  # the first one shows its own progress notification
    if not first:
        notify("CloudTray", t("b_running", name=job.name))
    if subprocess.run(["systemctl", "--user", "start", job.unit], capture_output=True).returncode == 0 and not first:
        notify("CloudTray", t("b_done", name=job.name))  # a failure is reported by the backup itself


def show(paths, drives):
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
    elif action == "convert":
        convert(paths, drives)
    elif action == "replace":
        convert(paths, drives, replace=True, assume_yes=assume_yes)
    elif action == "web":
        view_on_web(paths, drives)
    elif action == "link":
        link(paths, drives)
    elif action == "share":
        link(paths, drives, public=True, assume_yes=assume_yes)
    elif action == "offline":
        make_offline(paths, drives, assume_yes)
    elif action == "open-offline":
        open_offline(paths, drives)
    elif action == "backup":
        back_up(paths, drives, assume_yes)
    elif action == "show":
        show(paths, drives)
    else:
        raise SystemExit(f"unknown action {action!r}")


__all__ = ["run", "drive_for", "Drive"]
