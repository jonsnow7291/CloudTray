"""One-way backups of a local folder to a cloud, keeping what each run replaces or deletes.

Layout on the cloud: CloudTray/<computer>/<name>/current  and  .../versions/<date_time>/
"""
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass

from . import config, downloads, units
from .i18n import t

ROOT = "CloudTray"
STAMP = "%Y-%m-%d_%H%M%S"
KEEP_DAYS = 30
CRYPT_PREFIX = "cloudtray-crypt-"
MIN_PASSWORD = 8
# things that are rebuilt by tools, and temporary files
EXCLUDES = ("node_modules/**", ".venv/**", "venv/**", "__pycache__/**", ".cache/**", ".~lock.*", "~$*", "*.tmp",
            "*.part", ".Trash-*/**")


class BackupError(Exception):
    pass


def default_folder():
    return f"{ROOT}/{platform.node() or 'computer'}"


def clean_folder(text):
    """A destination typed by the user, as a path inside the cloud. "" stands for the default."""
    parts = [p for p in text.strip().split("/") if p not in ("", ".")]
    if ".." in parts:
        raise BackupError(t("b_bad_folder"))
    folder = "/".join(parts)
    return "" if folder == default_folder() else folder


@dataclass
class Backup:
    id: str
    source: str
    remote: str  # e.g. "gdrive:"
    keep_days: int = KEEP_DAYS
    folder: str = ""  # where in the cloud; empty means CloudTray/<computer>
    encrypted: bool = False

    @property
    def name(self):
        return os.path.basename(self.source.rstrip("/"))

    @property
    def cloud_path(self):
        return f"{self.remote}{self.folder or default_folder()}/{self.id}"

    @property
    def crypt_remote(self):
        return f"{CRYPT_PREFIX}{self.id}"

    @property
    def destination(self):
        """Where rclone writes: the cloud folder itself, or through the encrypting remote that wraps it."""
        return f"{self.crypt_remote}:" if self.encrypted else self.cloud_path

    @property
    def unit(self):
        return f"cloudtray-backup-{self.id}.service"

    @property
    def timer(self):
        return f"cloudtray-backup-{self.id}.timer"

    @property
    def done_flag(self):
        """Exists once a backup has finished well: the file manager marks the folder from then on."""
        return f"{config.STATE_DIR}/backup-{self.id}.ok"

    @property
    def log(self):
        return f"{config.STATE_DIR}/backup-{self.id}.log"


def _file():
    return f"{config.CONFIG_DIR}/backups.json"


def load():
    try:
        with open(_file()) as f:
            return [Backup(**entry) for entry in json.load(f)]
    except (OSError, ValueError, TypeError):
        return []


def _save(backups):
    os.makedirs(config.CONFIG_DIR, exist_ok=True)
    with open(_file(), "w") as f:
        json.dump([asdict(b) for b in backups], f, indent=2)


def find(ident):
    for b in load():
        if b.id == ident:
            return b
    raise BackupError(t("b_unknown", name=ident))


def _inside(path, parent):
    return path == parent or path.startswith(parent.rstrip("/") + "/")


def check_source(source, drives):
    """A folder that is safe to back up: not the whole home, nor anything already synced or mounted."""
    source = os.path.realpath(os.path.expanduser(source))
    if not os.path.isdir(source):
        raise BackupError(t("b_missing", path=source))
    if source in ("/", os.path.realpath(config.HOME)):
        raise BackupError(t("b_too_broad"))
    for d in drives:
        for managed in (os.path.realpath(d.local), os.path.realpath(d.local) + "-offline"):
            if _inside(source, managed) or _inside(managed, source):
                raise BackupError(t("b_managed", path=managed))
    return source


def command(b, stamp, flags=()):
    base = b.destination
    args = ["sync", b.source, f"{base}/current", "--backup-dir", f"{base}/versions/{stamp}", "--create-empty-src-dirs"]
    for pattern in EXCLUDES:
        args += ["--exclude", pattern]
    return ["rclone", *args, *flags, "-v", "--log-file", b.log]


def run(b, flags=()):
    """Make one backup. Refuses an empty or missing source, which usually means something went wrong."""
    if not os.path.isdir(b.source) or not os.listdir(b.source):
        raise BackupError(t("b_empty", path=b.source))
    os.makedirs(config.STATE_DIR, exist_ok=True)
    first = not os.path.exists(b.done_flag)
    if _run_with_progress(b, command(b, time.strftime(STAMP), flags), first) != 0:
        raise BackupError(t("b_failed", name=b.name, log=b.log))
    open(b.done_flag, "w").close()
    prune(b, flags)


SLOW = 10  # seconds after which a routine backup also shows its progress


def progress(stats):
    """(percentage, text) for rclone's core/stats."""
    done, total = stats.get("bytes", 0), stats.get("totalBytes", 0)
    if not total:
        return 0, t("b_preparing")
    row = dict(bytes=done, size=total, speed=stats.get("speed") or 0, eta=stats.get("eta"))
    return min(99, done * 100 // total), downloads.describe(row)


def _run_with_progress(b, cmd, first):
    """Run rclone and keep one notification updated: always on the first backup, later only if it is slow."""
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    if not os.path.isdir(runtime):
        return subprocess.run(cmd).returncode  # nowhere to publish the progress: back up anyway
    sock = f"{runtime}/cloudtray-backup-{b.id}.sock"
    if os.path.exists(sock):
        os.remove(sock)
    # --check-first lists everything before copying, so the total and the percentage are real
    process = subprocess.Popen([*cmd, "--check-first", "--rc", "--rc-addr", f"unix://{sock}", "--rc-no-auth"])
    title, ident, started = t("b_running", name=b.name), None, time.monotonic()
    shown = first
    if first:
        ident = downloads.notify(title, t("b_preparing"), 0)
    while True:
        try:
            code = process.wait(timeout=2)
            break
        except subprocess.TimeoutExpired:
            shown = shown or time.monotonic() - started >= SLOW
            stats = downloads.rc_call(sock, "core/stats") if shown else None
            if stats:
                pct, text = progress(stats)
                ident = downloads.notify(title, text, pct, ident)
    if shown:
        message = t("b_done", name=b.name) if code == 0 else t("b_failed", name=b.name, log=b.log)
        downloads.notify(title, message, 100, ident, final=True)
    return code


def old_versions(names, keep_days, now):
    """Version folders older than `keep_days`. Anything not named by CloudTray is left alone."""
    old = []
    for name in names:
        name = name.rstrip("/")
        if re.fullmatch(r"\d{4}-\d\d-\d\d_\d{6}", name) and now - time.mktime(time.strptime(name, STAMP)) > keep_days * 86400:
            old.append(name)
    return old


def prune(b, flags=()):
    if b.keep_days <= 0:
        return
    listed = subprocess.run(["rclone", "lsf", "--dirs-only", f"{b.destination}/versions", *flags],
                            capture_output=True, text=True)
    for name in old_versions(listed.stdout.splitlines(), b.keep_days, time.time()):
        subprocess.run(["rclone", "purge", f"{b.destination}/versions/{name}", *flags], capture_output=True)


def render_unit(b):
    flock = shutil.which("flock") or "/usr/bin/flock"
    return f"""[Unit]
Description=CloudTray: backup {b.id}
After=network-online.target

[Service]
Type=oneshot
EnvironmentFile=-{config.CONFIG_DIR}/limit.env
ExecStart={flock} %t/cloudtray-sync.lock "{units._unit_text(sys.executable)}" -m cloudtray backup run {b.id}
"""


def render_timer(b):
    return f"""[Unit]
Description=CloudTray: daily backup {b.id}

[Timer]
OnCalendar=daily
Persistent=true
RandomizedDelaySec=15min

[Install]
WantedBy=timers.target
"""


def _update_overlay():
    from . import integration
    integration.write_overlay_map(config.load())


def _create_crypt(b, password):
    """An rclone "crypt" remote over the backup folder. The password goes through stdin, never in clear on argv."""
    if len(password) < MIN_PASSWORD:
        raise BackupError(t("b_short_password", n=MIN_PASSWORD))
    hidden = subprocess.run(["rclone", "obscure", "-"], input=password, capture_output=True, text=True)
    if hidden.returncode == 0:
        made = subprocess.run(["rclone", "config", "create", b.crypt_remote, "crypt", f"remote={b.cloud_path}",
                               f"password={hidden.stdout.strip()}", "--no-obscure", "--non-interactive"],
                              capture_output=True, text=True)
    if hidden.returncode != 0 or made.returncode != 0:
        raise BackupError(t("b_crypt_failed"))


def _holds_other_files(b, flags=()):
    """True if the cloud folder has content that this password cannot read (a plain copy, or another password)."""
    def listed(path):
        return subprocess.run(["rclone", "lsf", path, "--max-depth", "1", *flags], capture_output=True, text=True)

    raw = listed(b.cloud_path)
    return raw.returncode == 0 and bool(raw.stdout.strip()) and not listed(f"{b.crypt_remote}:").stdout.strip()


def forget_password(b):
    subprocess.run(["rclone", "config", "delete", b.crypt_remote], capture_output=True)


def restore(b, target, flags=()):
    """Copy the current version of a backup (decrypting it if needed) into `target`, never over newer files."""
    result = subprocess.run(["rclone", "copy", f"{b.destination}/current", target, "--update", *flags],
                            capture_output=True, text=True)
    if result.returncode != 0:
        raise BackupError((result.stderr.strip().splitlines() or ["rclone error"])[-1])


def recover(cloud_path, password, target, flags=()):
    """Download an encrypted backup made on any computer, knowing only where it is and its password.

    The decrypting remote exists only in the environment of these commands: nothing is saved in rclone's config.
    """
    hidden = subprocess.run(["rclone", "obscure", "-"], input=password, capture_output=True, text=True)
    if hidden.returncode != 0:
        raise BackupError(t("b_crypt_failed"))
    env = dict(os.environ, RCLONE_CONFIG_CTRECOVER_TYPE="crypt", RCLONE_CONFIG_CTRECOVER_REMOTE=cloud_path,
               RCLONE_CONFIG_CTRECOVER_PASSWORD=hidden.stdout.strip())
    # with a wrong password no name can be decrypted, so nothing shows up
    found = subprocess.run(["rclone", "lsf", "ctrecover:current", "--max-depth", "1", *flags],
                           capture_output=True, text=True, env=env)
    if found.returncode != 0 or not found.stdout.strip():
        raise BackupError(t("b_wrong_password"))
    result = subprocess.run(["rclone", "copy", "ctrecover:current", target, "--update", *flags],
                            capture_output=True, text=True, env=env)
    if result.returncode != 0:
        raise BackupError((result.stderr.strip().splitlines() or ["rclone error"])[-1])


def rewrite_units():
    """Bring the units of existing backups up to date."""
    for b in load():
        units._write(b.unit, render_unit(b))
    units._systemctl("daemon-reload")


def add(source, remote, drives, keep_days=KEEP_DAYS, folder="", password=None):
    source = check_source(source, drives)
    backups = load()
    if any(b.source == source and b.remote == remote for b in backups):
        raise BackupError(t("b_exists", path=source))
    ident = base = config.slug(os.path.basename(source))
    n = 2
    while any(b.id == ident for b in backups):
        ident, n = f"{base}-{n}", n + 1
    b = Backup(ident, source, remote, keep_days, clean_folder(folder), password is not None)
    if b.encrypted:
        _create_crypt(b, password)
        flags = next((d.rclone_flags for d in drives if d.remote == b.remote), [])
        if _holds_other_files(b, flags):
            forget_password(b)
            raise BackupError(t("b_taken_folder", path=b.cloud_path))
    _save(backups + [b])
    os.makedirs(config.SYSTEMD_DIR, exist_ok=True)
    units._write(b.unit, render_unit(b))
    units._write(b.timer, render_timer(b))
    units._systemctl("daemon-reload")
    units._systemctl("enable", "--now", b.timer)
    _update_overlay()
    return b


def remove(b):
    """Stop backing up. What is already in the cloud is kept."""
    units._systemctl("disable", "--now", b.timer)
    units._systemctl("stop", b.unit)
    for name in (b.unit, b.timer):
        path = f"{config.SYSTEMD_DIR}/{name}"
        if os.path.exists(path):
            os.remove(path)
    units._systemctl("daemon-reload")
    _save([other for other in load() if other.id != b.id])
    for path in (b.log, b.done_flag, f"{config.CONFIG_DIR}/backup-{b.id}.instant"):
        if os.path.exists(path):
            os.remove(path)
    _update_overlay()
