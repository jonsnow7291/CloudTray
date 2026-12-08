"""Generate and install the systemd user units for each configured drive."""
import os
import shlex
import shutil
import subprocess

from .config import CONFIG_DIR, STATE_DIR, SYSTEMD_DIR
from .util import add_temp_rules


def _rclone():
    path = shutil.which("rclone")
    if not path:
        raise SystemExit("rclone is not installed")
    return path


def _fusermount():
    return shutil.which("fusermount3") or shutil.which("fusermount") or "/usr/bin/fusermount3"


def dir_cache_time(d):
    """How long a mount remembers folder listings.

    Drive, OneDrive and Dropbox report changes (--poll-interval), so listings can be kept for long: changed folders
    are refreshed within seconds anyway. Other backends only notice changes when the listing expires.
    """
    reports_changes = any(name in d.web for name in ("drive.google", "onedrive", "dropbox"))
    return "24h" if reports_changes else "5m"


def mount_args(d):
    return ["mount", d.remote, d.local, "--vfs-cache-mode", "full", "--vfs-cache-max-size", f"{d.cache_bytes}B",  # without a unit rclone reads KiB
           
            "--vfs-cache-max-age", "720h", "--vfs-cache-poll-interval", "5m", "--dir-cache-time", dir_cache_time(d),
            "--poll-interval", "30s", "--rc", "--rc-addr", f"unix://{d.rc_socket}", "--rc-no-auth",
            "--log-level", "NOTICE", "--log-file", d.log, *d.rclone_flags]


def sync_args(d):
    """Arguments shared by the periodic run and the (re)sync runs."""
    return ["--compare", d.compare, "--create-empty-src-dirs", "--resilient", "--recover", "--max-lock", "5m",
            "--conflict-resolve", "newer", "--max-delete", str(d.max_delete),
            "--filters-file", d.filters, *d.rclone_flags]


def _unit_text(text):
    return text.replace("%", "%%").replace("$", "$$")


def render_mount(d, rclone=None):
    exe = shlex.join([rclone or _rclone(), *mount_args(d)])
    return f"""[Unit]
Description=CloudTray: mount {d.name}
After=network-online.target
Wants=network-online.target

[Service]
Type=notify
EnvironmentFile=-{CONFIG_DIR}/limit.env
ExecStartPre=-{shlex.join([shutil.which("rm") or "/usr/bin/rm", "-f", d.rc_socket])}
ExecStart={exe}
ExecStop={shlex.join([_fusermount(), "-uz", d.local])}
Restart=on-failure
RestartSec=15

[Install]
WantedBy=default.target
"""


def render_sync(d, rclone=None):
    exe = shlex.join([rclone or _rclone(), "bisync", d.remote, d.local, *sync_args(d), "-v", "--log-file", d.log])
    # one sync at a time: the others wait for their turn (%t is the user runtime directory)
    flock = shutil.which("flock") or "/usr/bin/flock"
    exe = f"{flock} %t/cloudtray-sync.lock {_unit_text(exe)}"
    return f"""[Unit]
Description=CloudTray: sync {d.name.replace("%", "%%")}
After=network-online.target

[Service]
Type=oneshot
EnvironmentFile=-{CONFIG_DIR}/limit.env
ExecStart={exe}
"""


def render_timer(d):
    return f"""[Unit]
Description=CloudTray: sync {d.name} periodically

[Timer]
OnStartupSec=3min
OnUnitInactiveSec={d.interval}min

[Install]
WantedBy=timers.target
"""


def _systemctl(*args):
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True)


def _write(name, text):
    with open(f"{SYSTEMD_DIR}/{name}", "w") as f:
        f.write(text)


def install(drives, say=print):
    for path in (SYSTEMD_DIR, STATE_DIR, CONFIG_DIR):
        os.makedirs(path, exist_ok=True)
    for d in drives:
        os.makedirs(d.local, exist_ok=True)
        if d.mode == "mount":
            _write(d.mount_unit, render_mount(d))
            say(f"wrote {d.mount_unit}")
        else:
            open(d.filters, "a").close()
            _write(d.sync_unit, render_sync(d))
            _write(d.timer_unit, render_timer(d))
            say(f"wrote {d.sync_unit} and {d.timer_unit}")
    _systemctl("daemon-reload")
    from . import config, integration
    integration.write_overlay_map(config.load())
    for d in drives:
        if d.mode == "mount":
            if not os.path.ismount(d.local) and os.listdir(d.local):
                say(f"! {d.local} is not empty: empty it before mounting {d.name}")
                continue
            r = _systemctl("enable", "--now", d.mount_unit)
            say(f"{d.name}: mount {'enabled' if r.returncode == 0 else 'FAILED: ' + r.stderr.strip()}")
        else:
            say(f"{d.name}: run `cloudtray first-sync {d.id}` once to download the initial copy "
                f"and start the timer")


def first_sync(d, say=print):
    if d.mode != "sync":
        raise SystemExit(f"{d.name} is a mount drive, nothing to sync")
    os.makedirs(d.local, exist_ok=True)
    os.makedirs(STATE_DIR, exist_ok=True)
    add_temp_rules(d.filters, d.web)
    cmd = [_rclone(), "bisync", d.remote, d.local, "--resync", *sync_args(d), "-v", "--log-file", d.log]
    say(f"{d.name}: initial sync (this can take a while, progress in {d.log})")
    rc = subprocess.run(cmd).returncode
    if rc != 0:
        raise SystemExit(f"initial sync failed (exit {rc}); see {d.log}")
    _systemctl("enable", "--now", d.timer_unit)
    say(f"{d.name}: done, timer enabled")


def uninstall(drives, say=print):
    for d in drives:
        for unit in (d.timer_unit, d.sync_unit, d.mount_unit):
            _systemctl("disable", "--now", unit)
            path = f"{SYSTEMD_DIR}/{unit}"
            if os.path.exists(path):
                os.remove(path)
                say(f"removed {unit}")
    _systemctl("daemon-reload")
