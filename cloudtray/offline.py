"""Keep a folder of a mounted drive available without internet, as its own two-way synced copy."""
import contextlib
import json
import os
import shutil
import subprocess
import threading

from . import config, folders, ipc, places, removal, units
from .i18n import t
from .util import escape_pattern, human_size

INTERVAL = 15  # minutes
# rclone bisync aborts when every file changed, which in a small folder is any edit. This file never changes.
MARKER = ".cloudtray-offline"


def add_marker(local):
    os.makedirs(local, exist_ok=True)
    path = os.path.join(local, MARKER)
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write("CloudTray keeps this folder available offline. Do not delete or edit this file.\n")


def entry_for(d, rel):
    """The [[drive]] settings of the offline copy of the folder `rel` (path parts) of mount `d`."""
    flags = list(d.rclone_flags)
    if "--drive-skip-gdocs" not in flags and "drive.google" in d.web:
        flags.append("--drive-skip-gdocs")  # Google documents have no real file to keep
    local = os.path.join(d.local + "-offline", *rel)
    if local.startswith(config.HOME + os.sep):
        local = "~" + local[len(config.HOME):]
    return dict(name=f"{rel[-1]} (offline)", remote=d.remote + "/".join(rel) + "/", mode="sync", local=local,
                interval=INTERVAL, max_delete=30, web=d.web, rclone_flags=flags)


def parent_of(copy, drives):
    """The mount a drive is the offline copy of, or None."""
    if copy.mode != "sync" or not copy.remote.endswith("/"):
        return None
    return next((d for d in drives if d.mode == "mount" and d.remote == copy.base_remote), None)


def overlapping(remote, drives):
    """An existing offline copy that contains, or is contained in, `remote`."""
    for other in drives:
        if other.mode == "sync" and other.remote.endswith("/") and \
                (remote.startswith(other.remote) or other.remote.startswith(remote)):
            return other
    return None


def affected_by(d, rel, drives):
    """Offline copies that hold `rel` of mount `d`, or are inside it."""
    wanted = d.remote + "".join(part + "/" for part in rel)
    return [c for c in drives if parent_of(c, drives) is d
            and (wanted.startswith(c.remote) or c.remote.startswith(wanted))]


def release(copy, rclone):
    """Upload what is pending, check it is all in the cloud and only then delete the local copy.

    Raises removal.RemovalError and keeps the copy if anything cannot be confirmed.
    """
    if subprocess.run(["systemctl", "--user", "start", copy.sync_unit], capture_output=True).returncode != 0:
        raise removal.RemovalError(t("r_upload_failed"))
    check = rclone(copy, "check", copy.local, copy.remote, "--one-way", "--size-only", "--filter-from", copy.filters)
    if check.returncode != 0:
        raise removal.RemovalError(t("r_upload_failed"))
    removal.remove(copy, delete_local=True, say=lambda _m: None)
    rclone(copy, "deletefile", copy.remote + MARKER)
    folder = os.path.dirname(copy.local.rstrip("/"))
    while folder.startswith(config.HOME + os.sep) and "-offline" in folder:
        try:
            os.rmdir(folder)  # only succeeds when empty
        except OSError:
            break
        folder = os.path.dirname(folder)


def rules_for(inner):
    """Filter rules that leave `inner` (path inside a copy) out, whether it is a file or a folder."""
    escaped = escape_pattern(inner)
    return [f"- /{escaped}", f"- /{escaped}/**"]


def _read_rules(path):
    try:
        with open(path) as f:
            return f.read().splitlines()
    except OSError:
        return []


def _write_rules(path, rules):
    with open(path, "w") as f:
        f.write("".join(rule + "\n" for rule in rules))


def excluded_rules(copy, inner):
    """The rules currently leaving `inner`, or a folder above it, out of the copy."""
    parts = inner.split("/")
    wanted = {r for i in range(len(parts)) for r in rules_for("/".join(parts[:i + 1]))}
    return [r for r in _read_rules(copy.filters) if r in wanted]


def _change_rules(copy, rules):
    """Apply new filter rules: bisync needs its baseline rebuilt. Restores the old ones if that fails."""
    old = _read_rules(copy.filters)
    _write_rules(copy.filters, rules)
    try:
        folders._resync(copy)
    except folders.FolderError as e:
        _write_rules(copy.filters, old)
        raise removal.RemovalError(str(e)) from e


@contextlib.contextmanager
def _paused(copy):
    """Upload what is pending, then keep the timer from syncing while the rules change."""
    def systemctl(*args):
        return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True)

    if systemctl("start", copy.sync_unit).returncode != 0:
        raise removal.RemovalError(t("r_upload_failed"))
    was_active = systemctl("is-active", copy.timer_unit).stdout.strip() == "active"
    systemctl("stop", copy.timer_unit)
    try:
        yield
    finally:
        if was_active:
            systemctl("start", copy.timer_unit)


def exclude(copy, inner, rclone):
    """Stop keeping one file or subfolder offline; the rest of the copy stays."""
    local = os.path.join(copy.local, inner)
    with _paused(copy):
        remote = copy.remote + (inner if os.path.isdir(local) else os.path.dirname(inner))
        args = ["check", local if os.path.isdir(local) else os.path.dirname(local), remote, "--one-way", "--size-only"]
        if not os.path.isdir(local):
            args += ["--include", "/" + escape_pattern(os.path.basename(inner))]
        if rclone(copy, *args).returncode != 0:
            raise removal.RemovalError(t("r_upload_failed"))
        _change_rules(copy, _read_rules(copy.filters) + rules_for(inner))
        if os.path.isdir(local):
            shutil.rmtree(local)
        else:
            os.remove(local)


def include(copy, inner):
    """Keep offline again something that had been left out."""
    drop = set(excluded_rules(copy, inner))
    with _paused(copy):
        _change_rules(copy, [r for r in _read_rules(copy.filters) if r not in drop])


def keep(d, rel, notify, bar, rclone):
    """Create the copy: check space, add it to the config and run the first sync."""
    entry = entry_for(d, rel)
    existing = overlapping(entry["remote"], config.load())
    if existing:
        notify(d.name, t("o_already", name=rel[-1], path=existing.local))
        return
    new = config.Drive(**entry)
    if os.path.isdir(new.local) and os.listdir(new.local):
        notify(d.name, t("o_not_empty", path=new.local), critical=True)
        return
    result = rclone(d, "size", entry["remote"], "--json", "--drive-skip-gdocs")
    try:
        info = json.loads(result.stdout)
        total, count = int(info["bytes"]), int(info["count"])
    except (ValueError, KeyError, TypeError):
        notify(d.name, t("o_failed", name=rel[-1]), critical=True)
        return
    if not count:
        notify(d.name, t("o_empty", name=rel[-1]), critical=True)
        return
    if total > shutil.disk_usage(config.HOME).free - 5_000_000_000:
        notify(d.name, t("f_space"), critical=True)
        return

    config.append_drive(entry)
    stop = threading.Event()

    def progress():
        while not stop.wait(2):
            have = sum(os.path.getsize(os.path.join(r, f)) for r, _d, fs in os.walk(new.local) for f in fs
                       if os.path.isfile(os.path.join(r, f)))
            bar.show(min(95, have * 100 // max(total, 1)),
                     f"{rel[-1]}: {human_size(have)} / {human_size(total)}")

    bar.show(0, t("o_starting", name=rel[-1], size=human_size(total)))
    watcher = threading.Thread(target=progress, daemon=True)
    watcher.start()
    try:
        add_marker(new.local)
        units.install([new], say=lambda _m: None)
        units.first_sync(new, say=lambda _m: None)
    except (SystemExit, OSError) as e:
        stop.set()
        config.remove_drive(new.id)  # leave no half configured drive behind; downloaded files stay
        bar.show(100, t("o_failed", name=rel[-1]), final=True)
        notify(d.name, f"{t('o_failed', name=rel[-1])} {e}", critical=True)
        return
    stop.set()
    watcher.join()
    places.update(config.load())
    bar.show(100, t("o_done", path=new.local), final=True)
    ipc.send("reload")  # the tray adds the new tab


__all__ = ["keep", "entry_for", "overlapping"]
