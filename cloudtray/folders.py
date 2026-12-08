"""Move a top-level folder between "kept on this computer" and "cloud only" for sync drives."""
import fcntl
import json
import os
import shutil
import subprocess
import time

from .config import STATE_DIR
from .i18n import t
from .units import _rclone, sync_args
from .util import add_temp_rules, filter_rule, sh


class FolderError(Exception):
    pass


def _systemctl(*args):
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True)


def _resync(d):
    add_temp_rules(d.filters, d.web)
    cmd = [_rclone(), "bisync", d.remote, d.local, "--resync", *sync_args(d), "-v", "--log-file", d.log]
    if subprocess.run(cmd, capture_output=True).returncode != 0:
        raise FolderError(f"bisync --resync failed, see {d.log}")


def _read_rules(path):
    try:
        with open(path) as f:
            return f.read().splitlines()
    except OSError:
        return []


def run(d, action, folder, say=print):
    if d.mode != "sync":
        raise FolderError("only sync drives support this")
    if not folder or "/" in folder or folder in (".", ".."):
        raise FolderError(t("f_bad"))
    os.makedirs(STATE_DIR, exist_ok=True)
    lock = open(f"{STATE_DIR}/folders.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        raise FolderError(t("f_busy")) from e

    was_active = _systemctl("is-active", d.timer_unit).stdout.strip() == "active"
    _systemctl("stop", d.timer_unit)
    while _systemctl("is-active", d.sync_unit).stdout.strip() == "activating":
        time.sleep(2)
    open(d.filters, "a").close()
    rule = filter_rule(folder)
    local = os.path.join(d.local, folder)
    try:
        if action == "release":
            if not os.path.isdir(local):
                raise FolderError(t("f_missing"))
            say(t("f_upload"))
            if _systemctl("start", d.sync_unit).returncode != 0:
                raise FolderError(f"sync failed, see {d.log}")
            say(t("f_verify"))
            chk = subprocess.run([_rclone(), "check", local, f"{d.remote}{folder}", "--one-way", "--size-only"],
                                 capture_output=True, text=True)
            if chk.returncode != 0:
                raise FolderError("verification failed: the local copy is not fully in the cloud")
            say(t("f_exclude"))
            rules = _read_rules(d.filters)
            if rule not in rules:
                with open(d.filters, "a") as f:
                    f.write(rule + "\n")
            _resync(d)
            say(t("f_free"))
            shutil.rmtree(local, ignore_errors=True)
            say(t("f_released", folder=folder))
        elif action == "keep":
            out = sh(_rclone(), "size", f"{d.remote}{folder}", "--json", timeout=300).stdout
            need = json.loads(out)["bytes"]
            free = shutil.disk_usage(os.path.dirname(d.local)).free
            if need > free - 5_000_000_000:
                raise FolderError(t("f_space"))
            say(t("f_k1"))
            rules = [r for r in _read_rules(d.filters) if r != rule]
            with open(d.filters, "w") as f:
                f.write("".join(r + "\n" for r in rules))
            say(t("f_k2", folder=folder))
            _resync(d)
            say(t("f_kept", folder=folder))
        else:
            raise FolderError(f"unknown action: {action}")
    finally:
        if was_active:
            _systemctl("start", d.timer_unit)
        lock.close()
