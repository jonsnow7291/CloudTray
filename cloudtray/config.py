"""Configuration: ~/.config/cloudtray/config.toml"""
import json
import os
import re
import tomllib
from dataclasses import dataclass, field

HOME = os.path.expanduser("~")
CONFIG_DIR = os.environ.get("CLOUDTRAY_CONFIG_DIR", f"{HOME}/.config/cloudtray")
STATE_DIR = os.environ.get("CLOUDTRAY_STATE_DIR", f"{HOME}/.local/state/cloudtray")
CACHE_DIR = os.environ.get("CLOUDTRAY_CACHE_DIR", f"{HOME}/.cache/cloudtray")
RCLONE_CACHE = f"{HOME}/.cache/rclone"
SYSTEMD_DIR = f"{HOME}/.config/systemd/user"
CONFIG_FILE = f"{CONFIG_DIR}/config.toml"

EXAMPLE = """\
# CloudTray configuration. One [[drive]] block per cloud.
# The remote must already exist in rclone (run `rclone config`).

[[drive]]
name = "Google Drive"
remote = "gdrive:"            # name of the rclone remote
mode = "mount"                # mount = on demand with a size-limited cache
local = "~/GoogleDrive"
cache_size = "5G"             # max size of the local cache (K, M, G, T)
web = "https://drive.google.com"
# note = "(includes Gmail and Photos)"   # optional text shown after the account usage
# rclone_flags = ["--drive-skip-shortcuts"]

[[drive]]
name = "Proton Drive"
remote = "proton:"
mode = "sync"                 # sync = two-way copy kept in sync (rclone bisync)
local = "~/ProtonDrive"
interval = 10                 # minutes between syncs
compare = "size,modtime"      # how files are compared
max_delete = 30               # abort if a run would delete more than this % of files
web = "https://drive.proton.me"
"""

_UNITS = {"": 1, "K": 1000, "M": 1000**2, "G": 1000**3, "T": 1000**4}


def parse_size(text):
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([KMGT]?)B?\s*", str(text).upper())
    if not m:
        raise ValueError(f"invalid size: {text!r}")
    return int(float(m.group(1)) * _UNITS[m.group(2)])


def slug(remote):
    return re.sub(r"[^a-z0-9]+", "-", remote.rstrip(":").lower()).strip("-") or "drive"


@dataclass
class Drive:
    name: str
    remote: str
    mode: str
    local: str
    web: str = ""
    note: str = ""
    cache_size: str = "5G"
    interval: int = 10
    compare: str = "size,modtime"
    max_delete: int = 30
    rclone_flags: list = field(default_factory=list)

    def __post_init__(self):
        # these end up in systemd units, where a line break would add commands; cloud folder names may contain one
        for value in (self.name, self.remote, self.local, *map(str, self.rclone_flags)):
            if any(ord(c) < 32 or ord(c) == 127 for c in value):
                raise ValueError(f"control characters are not allowed: {value!r}")
        if ":" not in self.remote:
            self.remote += ":"
        if self.mode not in ("mount", "sync"):
            raise ValueError(f"{self.name}: mode must be 'mount' or 'sync'")
        self.local = os.path.expanduser(self.local)

    @property
    def base_remote(self):
        """The rclone remote itself, without the folder some drives point to."""
        return self.remote.split(":", 1)[0] + ":"

    @property
    def id(self):
        return slug(self.remote)

    @property
    def log(self):
        return f"{STATE_DIR}/{self.id}.log"

    @property
    def filters(self):
        return f"{CONFIG_DIR}/{self.id}.filters"

    @property
    def rc_socket(self):
        """Unix socket of the mount's remote-control API, inside the user-only runtime directory."""
        runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        return f"{runtime}/cloudtray-{self.id}.sock"

    @property
    def cache_bytes(self):
        return parse_size(self.cache_size)

    @property
    def mount_unit(self):
        return f"cloudtray-{self.id}-mount.service"

    @property
    def sync_unit(self):
        return f"cloudtray-{self.id}-sync.service"

    @property
    def timer_unit(self):
        return f"cloudtray-{self.id}-sync.timer"

    @property
    def main_unit(self):
        return self.mount_unit if self.mode == "mount" else self.sync_unit


def load(path=CONFIG_FILE):
    if not os.path.exists(path):
        return []
    with open(path, "rb") as f:
        data = tomllib.load(f)
    drives = []
    for entry in data.get("drive", []):
        known = {k: v for k, v in entry.items() if k in Drive.__dataclass_fields__}
        drives.append(Drive(**known))
    return drives


def _toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    return json.dumps(str(v), ensure_ascii=False)


def append_drive(entry, path=CONFIG_FILE):
    """Add a [[drive]] table to the config file. `entry` keeps `local` as the user wrote it (e.g. ~/Cloud)."""
    existing = {d.id for d in load(path)}
    new_id = slug(entry["remote"])
    if new_id in existing:
        raise ValueError(f"a drive for {entry['remote']} is already configured")
    new = Drive(**entry)  # validates the fields
    for other in load(path):
        if os.path.realpath(other.local) == os.path.realpath(new.local):
            raise ValueError(f"{entry['local']} is already used by {other.name}: choose another folder")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    block = "\n[[drive]]\n" + "".join(f"{k} = {_toml_value(v)}\n" for k, v in entry.items())
    with open(path, "a") as f:
        f.write(block)
    return new_id


def remove_drive(ident, path=CONFIG_FILE):
    """Delete the [[drive]] table whose remote (or id) matches `ident`, keeping everything else untouched."""
    try:
        with open(path) as f:
            lines = f.readlines()
    except OSError:
        return False
    starts = [i for i, line in enumerate(lines) if line.strip() == "[[drive]]"]
    for n, begin in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(lines)
        m = re.search(r'^\s*remote\s*=\s*"([^"]+)"', "".join(lines[begin:end]), re.M)
        if m and ident in (m.group(1), slug(m.group(1))):
            while begin > 0 and not lines[begin - 1].strip():
                begin -= 1
            with open(path, "w") as f:
                f.writelines(lines[:begin] + lines[end:])
            return True
    return False


def update_drive(ident, changes, path=CONFIG_FILE):
    """Change keys of one [[drive]] table, leaving the rest of the file (comments included) as it was."""
    with open(path) as f:
        lines = f.readlines()
    starts = [i for i, line in enumerate(lines) if line.strip() == "[[drive]]"]
    for n, begin in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(lines)
        block = "".join(lines[begin:end])
        m = re.search(r'^\s*remote\s*=\s*"([^"]+)"', block, re.M)
        if not (m and ident in (m.group(1), slug(m.group(1)))):
            continue
        for key, value in changes.items():
            line = f"{key} = {_toml_value(value)}\n"
            block, found = re.subn(rf"^[ \t]*{key}[ \t]*=.*\n?", lambda _m: line, block, count=1, flags=re.M)
            if not found:
                block = block.rstrip("\n") + "\n" + line + "\n"
        data = tomllib.loads(block)["drive"][0]
        Drive(**{k: v for k, v in data.items() if k in Drive.__dataclass_fields__})  # validates before writing
        with open(path, "w") as f:
            f.write("".join(lines[:begin]) + block + "".join(lines[end:]))
        return True
    return False


def write_example(path=CONFIG_FILE):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        return False
    with open(path, "w") as f:
        f.write(EXAMPLE)
    return True
