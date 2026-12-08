"""Helpers: subprocess, systemd, formatting, rclone log parsing."""
import glob
import os
import json
import re
import subprocess
import time

from .i18n import language, t


def sh(*args, timeout=15):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except Exception:
        return subprocess.CompletedProcess(args, 1, "", "")


def sd_show(unit, *props):
    cmd = ["systemctl", "--user", "--timestamp=unix", "show", unit]
    for p in props:
        cmd += ["-p", p]
    out = {}
    for line in sh(*cmd).stdout.splitlines():
        k, _, v = line.partition("=")
        out[k] = v
    return out


def epoch(value):
    """systemd prints unix timestamps as '@1700000000'."""
    return int(value[1:]) if value and value.startswith("@") and value[1:].isdigit() else None


def human_size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            text = f"{n:.0f}" if unit == "B" else f"{n:.1f}"
            if language() == "es":
                text = text.replace(".", ",")
            return f"{text} {unit}"
        n /= 1000


def ago(ts, now=None):
    s = int((now or time.time()) - ts)
    if s < 60:
        return t("ago_secs")
    if s < 3600:
        return t("ago_min", n=s // 60)
    if s < 86400:
        return t("ago_h", n=s // 3600)
    return t("ago_d", n=s // 86400)


def inn(ts, now=None):
    s = int(ts - (now or time.time()))
    if s < 60:
        return t("in_lt_min")
    if s < 3600:
        return t("in_min", n=s // 60)
    return t("in_h", n=s // 3600)


def clock(ts):
    return time.strftime("%H:%M", time.localtime(ts))


def read_tail(path, size=400_000):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            end = f.tell()
            f.seek(max(0, end - size))
            return f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []


# --- bisync log parsing -------------------------------------------------------
EVENT = re.compile(r"^(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d) \w+\s*: - (Path[12])\s+File (.*?)\s{2,}- (.+)$")
KINDS = {"is new": "new", "is newer": "changed", "was deleted": "deleted",
         "changed size": "changed", "is larger": "changed", "is smaller": "changed"}


def parse_events(lines, limit=10):
    """Return [(HH:MM, kind, direction, name)], newest first. Path1 is the cloud, Path2 this computer."""
    events = []
    for line in lines:
        m = EVENT.match(line)
        if m and m.group(3).strip() in KINDS:
            direction = "down" if m.group(2) == "Path1" else "up"
            events.append((m.group(1)[11:16], KINDS[m.group(3).strip()], direction, m.group(4).strip()))
    return events[-limit:][::-1]


def format_event(kind, direction, name):
    mark = "🗑" if kind == "deleted" else ("↓" if direction == "down" else "↑")
    return f"{mark}  {name}  ({kind})"


def last_run(lines):
    start = 0
    for i, line in enumerate(lines):
        if "Bisyncing with Comparison Settings" in line:
            start = i
    return lines[start:]


# --- filters file -------------------------------------------------------------
def escape_pattern(name):
    return re.sub(r"([\[\]*?{}\\])", r"\\\1", name)


def filter_rule(folder):
    return f"- /{escape_pattern(folder)}/**"


# editor locks, partial downloads and file manager trash: not worth syncing or listing
TEMP_RULES = ("- .~lock.*", "- ~$*", "- *.tmp", "- *.part", "- .Trash-*/**")


# Microsoft protects the Personal Vault: listing it fails and aborts the whole sync (its name follows the account language)
ONEDRIVE_RULES = ("- /Personal Vault/**", "- /Almacén personal/**")


def is_temporary(path):
    parts = path.split("/")
    name = parts[-1]
    return (any(p.startswith(".Trash-") for p in parts) or name.startswith((".~lock.", "~$"))
            or name.endswith((".tmp", ".part", ".trashinfo")))


def add_temp_rules(path, web=""):
    """Add the exclusions to a filters file. Only call it right before a --resync, which the change requires."""
    try:
        with open(path) as f:
            rules = f.read().splitlines()
    except OSError:
        rules = []
    wanted = TEMP_RULES + (ONEDRIVE_RULES if "onedrive" in web else ())
    missing = [r for r in wanted if r not in rules]
    if missing:
        with open(path, "w") as f:
            f.write("".join(r + "\n" for r in rules + missing))


_events_cache = {}


def log_events(path):
    """parse_events of the end of a log, read again only when the file has changed."""
    try:
        st = os.stat(path)
    except OSError:
        return []
    stamp = (st.st_mtime_ns, st.st_size)
    if _events_cache.get(path, (None, None))[0] != stamp:
        _events_cache[path] = (stamp, parse_events(read_tail(path)))
    return _events_cache[path][1]


def vfs_dirs(cache, kind, name):
    """rclone's cache folders of a remote, `kind` being "vfs" or "vfsMeta".

    They are called "name", or "name{hash}" when the mount overrides options of the remote.
    """
    base = f"{cache}/{kind}/{glob.escape(name)}"
    exact = f"{cache}/{kind}/{name}"
    return sorted(glob.glob(base + "{*")) + ([exact] if os.path.isdir(exact) else [])


def released_folders(path):
    out = set()
    try:
        with open(path) as f:
            for line in f:
                m = re.match(r"^- /(.+)/\*\*\s*$", line)
                if m:
                    out.add(re.sub(r"\\(.)", r"\1", m.group(1)))
    except OSError:
        pass
    return out


def rclone_about(remote):
    r = sh("rclone", "about", remote, "--json", timeout=60)
    try:
        return json.loads(r.stdout)
    except Exception:
        return None
