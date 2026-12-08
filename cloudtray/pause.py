"""Pause every sync and backup at once, and limit the speed used. Mounted folders keep working."""
import json
import os
import subprocess

from . import config, downloads

LIMITS = ("", "500k", "1M", "2M", "5M", "10M")


def _systemctl(*args):
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True)


def _paused_file():
    return f"{config.STATE_DIR}/paused.json"


def is_paused():
    return os.path.exists(_paused_file())


def _active_timers():
    out = _systemctl("list-units", "cloudtray-*.timer", "--state=active", "--plain", "--no-legend").stdout
    return [line.split()[0] for line in out.splitlines() if line.strip()]


def pause_all():
    """Stop the timers that are running now and remember them, so those paused by hand stay paused later."""
    try:
        with open(_paused_file()) as f:
            before = json.load(f)
    except (OSError, ValueError):
        before = []
    timers = sorted(set(before) | set(_active_timers()))
    os.makedirs(config.STATE_DIR, exist_ok=True)
    with open(_paused_file(), "w") as f:
        json.dump(timers, f)
    for timer in timers:
        _systemctl("stop", timer)


def resume_all():
    try:
        with open(_paused_file()) as f:
            timers = json.load(f)
    except (OSError, ValueError):
        timers = []
    if is_paused():
        os.remove(_paused_file())
    for timer in timers:
        _systemctl("start", timer)


def limit_file():
    return f"{config.CONFIG_DIR}/limit.env"


def limit():
    try:
        with open(limit_file()) as f:
            value = f.read().strip().partition("=")[2]
    except OSError:
        return ""
    return value if value in LIMITS else ""


def set_limit(value, drives):
    """The units read this file at start (RCLONE_BWLIMIT); running mounts are told right away."""
    os.makedirs(config.CONFIG_DIR, exist_ok=True)
    with open(limit_file(), "w") as f:
        f.write(f"RCLONE_BWLIMIT={value}\n" if value else "")
    for d in drives:
        if d.mode == "mount":
            downloads.rc_call(d.rc_socket, "core/bwlimit", {"rate": value or "off"})
