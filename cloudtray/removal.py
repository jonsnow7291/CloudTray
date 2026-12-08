"""Stop managing a cloud: remove its services, settings and caches. Files in the cloud are never touched."""
import glob
import os
import shutil
import subprocess

from . import config
from .config import CACHE_DIR, CONFIG_DIR, HOME, RCLONE_CACHE, STATE_DIR, SYSTEMD_DIR
from .i18n import t
from .util import vfs_dirs


class RemovalError(Exception):
    pass


def _systemctl(*args):
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True)


def bisync_state_files(d, directory=f"{RCLONE_CACHE}/bisync"):
    """rclone keeps bisync listings named '<remote>_<local path with / replaced by _>...'."""
    name = d.base_remote.rstrip(":")
    mangled = d.local.strip("/").replace("/", "_")
    return [p for p in glob.glob(f"{directory}/{name}_*") if mangled in os.path.basename(p)]


def safe_to_delete(path):
    real = os.path.realpath(path)
    return real not in ("/", os.path.realpath(HOME)) and len(real.strip("/").split("/")) >= 2


def dependents(d):
    """What exists only because of this cloud: its offline copies and the backups sent to it."""
    from . import backup, offline
    drives = config.load()
    mine = next((o for o in drives if o.id == d.id), d)
    copies = [c for c in drives if offline.parent_of(c, drives) is mine]
    backups = [b for b in backup.load() if d.mode == "mount" and b.remote == d.base_remote]
    return copies, backups


def remove_completely(d, say=print):
    """Remove a cloud with everything CloudTray made for it, including the login. Cloud files stay."""
    from . import backup
    copies, backups = dependents(d)
    # upload first, so that a failure stops everything before anything is deleted
    for drive in [*copies, d]:
        if drive.mode == "sync" and os.path.isdir(drive.local):
            say(t("r_uploading"))
            if _systemctl("start", drive.sync_unit).returncode != 0:
                raise RemovalError(t("r_upload_failed"))
    for b in backups:
        backup.remove(b)
        if b.encrypted:
            backup.forget_password(b)
    for copy in copies:
        remove(copy, delete_local=True, say=say)
    remove(d, delete_local=True, delete_remote=True, say=say)
    if d.mode == "mount":
        try:
            os.rmdir(d.local + "-offline")  # only if empty
        except OSError:
            pass


def remove(d, delete_local=False, delete_remote=False, say=print):
    # Make sure nothing is lost before the local copy goes away.
    if delete_local and d.mode == "sync" and os.path.isdir(d.local):
        say(t("r_uploading"))
        if _systemctl("start", d.sync_unit).returncode != 0:
            raise RemovalError(t("r_upload_failed"))

    say(t("r_stopping"))
    for unit in (d.timer_unit, d.sync_unit, d.mount_unit):
        _systemctl("disable", "--now", unit)
    if os.path.ismount(d.local):
        subprocess.run([shutil.which("fusermount3") or "fusermount3", "-uz", d.local], capture_output=True)

    say(t("r_cleaning"))
    for unit in (d.timer_unit, d.sync_unit, d.mount_unit):
        path = f"{SYSTEMD_DIR}/{unit}"
        if os.path.exists(path):
            os.remove(path)
        shutil.rmtree(f"{path}.d", ignore_errors=True)
    _systemctl("daemon-reload")
    config.remove_drive(d.id)
    from . import integration
    integration.write_overlay_map(config.load())
    from . import places
    places.update(config.load())

    for path in (d.filters, d.filters + ".md5", d.log, f"{STATE_DIR}/{d.id}.activity",
                 f"{STATE_DIR}/{d.id}.account", f"{STATE_DIR}/{d.id}.restored",
                 f"{CONFIG_DIR}/{d.id}.instant", f"{CONFIG_DIR}/{d.id}.delete-warned",
                 f"{STATE_DIR}/{d.id}.health",
                 f"{STATE_DIR}/{d.id}.foreign.json", f"{CACHE_DIR}/{d.id}-sizes.json"):
        if os.path.exists(path):
            os.remove(path)
    name = d.base_remote.rstrip(":")
    # the cache and the login belong to the remote: keep them while another drive uses it
    shared = any(o.base_remote == d.base_remote for o in config.load())
    for path in [] if shared else vfs_dirs(RCLONE_CACHE, "vfs", name) + vfs_dirs(RCLONE_CACHE, "vfsMeta", name):
        shutil.rmtree(path, ignore_errors=True)
    for path in bisync_state_files(d):
        os.remove(path)

    if os.path.isdir(d.local) and not os.path.ismount(d.local):
        if delete_local and d.mode == "mount":
            # never delete recursively here: if the folder still showed the cloud, that would erase it
            try:
                os.rmdir(d.local)
            except OSError:
                pass
        elif delete_local:
            if not safe_to_delete(d.local):
                raise RemovalError(f"refusing to delete {d.local}")
            say(t("r_deleting_local"))
            shutil.rmtree(d.local, ignore_errors=True)
        elif not os.listdir(d.local):
            pass  # an empty folder is harmless; leave it where the user expects it

    if delete_remote and not shared:
        subprocess.run(["rclone", "config", "delete", name], capture_output=True)
    say(t("r_done", name=d.name))


__all__ = ["remove", "RemovalError", "bisync_state_files", "safe_to_delete", "CONFIG_DIR"]
