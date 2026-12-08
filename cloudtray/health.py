"""Notice when a drive needs a new login or has not worked for a while."""
import json
import os
import time

from . import config
from .util import epoch, read_tail, sd_show, sh

AUTH_ERRORS = ("invalid_grant", "empty token found", "token expired and there's no refresh token",
               "invalid refresh token", "incorrect login credentials")
OAUTH_BACKENDS = ("drive", "onedrive", "dropbox", "box", "pcloud")  # a browser login can fix these
REPEAT = 4 * 3600        # remind again while the problem lasts
MOUNT_LIMIT = 10 * 60    # unmounted for this long is a problem
RECENT = 10 * 60         # a working mount with a login error this recent still needs attention


def auth_error_since(lines, since):
    """True if an rclone log has a login error written after `since` (epoch seconds)."""
    for line in lines:
        if any(e in line.lower() for e in AUTH_ERRORS):
            try:
                if time.mktime(time.strptime(line[:19], "%Y/%m/%d %H:%M:%S")) >= since:
                    return True
            except ValueError:
                continue
    return False


def evaluate(now, state, ok_at, failing, auth, limit):
    """Decide what to report. `ok_at` is when it last worked (None if unknown now).

    Returns (problem, notify, new_state) with problem in {None, "auth", "stalled"}.
    """
    last_ok = max(state.get("last_ok", now), ok_at or 0)
    problem = None
    if auth:
        problem = "auth"
    elif failing and now - last_ok >= limit:
        problem = "stalled"
    notify = bool(problem) and (problem != state.get("problem") or now - state.get("notified", 0) >= REPEAT)
    notified = now if notify else state.get("notified", 0)
    return problem, notify, {"last_ok": last_ok, "problem": problem, "notified": notified if problem else 0}


def _observe(d, now):
    """(when it last worked or None, is it failing, from when to look for login errors, time limit)"""
    if d.mode == "mount":
        up = os.path.ismount(d.local) and sd_show(d.mount_unit, "ActiveState").get("ActiveState") == "active"
        enabled = sh("systemctl", "--user", "is-enabled", d.mount_unit).stdout.strip() == "enabled"
        return (now if up else None), enabled and not up, (now - RECENT if up else None), MOUNT_LIMIT
    paused = sh("systemctl", "--user", "is-active", d.timer_unit).stdout.strip() != "active"
    props = sd_show(d.sync_unit, "ExecMainExitTimestamp", "ExecMainStatus")
    ran = epoch(props.get("ExecMainExitTimestamp"))
    good = bool(ran) and props.get("ExecMainStatus") == "0"
    failed = bool(ran) and not good
    return (ran if good else None), failed and not paused, None, max(3600, 6 * d.interval * 60)


def check(d):
    """Returns (problem, notify, last_ok) and remembers the state across restarts."""
    path = f"{config.STATE_DIR}/{d.id}.health"
    try:
        with open(path) as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    now = time.time()
    ok_at, failing, since, limit = _observe(d, now)
    if since is None and failing:
        since = state.get("last_ok", now - RECENT)
    auth = since is not None and auth_error_since(read_tail(d.log), since)
    problem, notify, state = evaluate(now, state, ok_at, failing, auth, limit)
    os.makedirs(config.STATE_DIR, exist_ok=True)
    with open(path, "w") as f:
        json.dump(state, f)
    return problem, notify, state["last_ok"]


def can_reconnect(d):
    for line in sh("rclone", "listremotes", "--long").stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == d.base_remote:
            return parts[1] in OAUTH_BACKENDS
    return False
