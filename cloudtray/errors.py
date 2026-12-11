"""Turn rclone's technical messages into something a person can act on, and keep the originals for the details."""
import os
import re
import time

from . import config
from .i18n import t
from .util import read_tail

# (key, fragments that identify it), the first match wins
KNOWN = (
    ("e_login", ("invalid_grant", "empty token found", "invalid refresh token", "incorrect login credentials",
                 "couldn't fetch token", "401 unauthorized", "unauthorized_client")),
    ("e_offline", ("no such host", "network is unreachable", "dial tcp", "connection refused", "i/o timeout",
                   "temporary failure in name resolution", "connection reset", "tls handshake timeout")),
    ("e_disk", ("no space left on device", "disk quota exceeded")),
    ("e_quota", ("storagequotaexceeded", "quota exceeded", "insufficient storage", "507 insufficient")),
    ("e_rate", ("ratelimitexceeded", "userratelimitexceeded", "too many requests", "error 429", "activitylimitreached")),
    ("e_permission", ("insufficientfilepermissions", "insufficient permissions", "permission denied", "error 403",
                      "accessdenied")),
    ("e_missing", ("directory not found", "object not found", "file not found", "error 404", "no such file")),
    ("e_lock", ("prior lock file found",)),
    ("e_deletes", ("too many deletes",)),
    ("e_busy", ("address already in use",)),
)
LINE = re.compile(r"^(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d) (?:ERROR|CRITICAL|NOTICE)\s*:\s*(.*)$")
KEEP = 100
# expected messages that rclone logs as errors: not worth worrying anyone
HARMLESS = ("detected external removal of cache file",  # printed after «Clear cache»
            "skipping unexportable google document", "dangling shortcut")


def known(text):
    """The key of the problem a message describes, or "" if it is not one we know."""
    lower = str(text).lower()
    for key, fragments in KNOWN:
        if any(fragment in lower for fragment in fragments):
            return key
    return ""


def _actions_log():
    return f"{config.STATE_DIR}/problems.log"


def record(message):
    """Remember a technical message that did not come from a log of its own."""
    line = f"{time.strftime('%Y/%m/%d %H:%M:%S')} ERROR : {' '.join(str(message).split())}"
    try:
        os.makedirs(config.STATE_DIR, exist_ok=True)
        old = read_tail(_actions_log(), 50_000)[-(KEEP - 1):]
        with open(_actions_log(), "w") as f:
            f.write("\n".join(old + [line]) + "\n")
    except OSError:
        pass


def explain(message):
    """The sentence to show for a failure. The original is kept for the details window."""
    record(message)
    key = known(message)
    return t(key) if key else str(message).strip()[-200:]


def problems(log, limit=40):
    """Newest first: [(when, plain sentence or "", technical line)] from a log and from recent actions."""
    found = {}
    for path in filter(None, (log, _actions_log())):
        for line in read_tail(path, 100_000):
            m = LINE.match(line)
            if not m:
                continue
            when, text = m.groups()
            if " NOTICE" in line[:30] and "Failed" not in text:
                continue
            if any(fragment in text.lower() for fragment in HARMLESS):
                continue
            key = known(text)
            found[(when, text)] = (when, t(key) if key else "", text)
    return sorted(found.values(), reverse=True)[:limit]


_counted = {}


def count(log):
    """How many problems `problems()` finds for a log, without reading the files again if they did not change."""
    stamp = []
    for path in filter(None, (log, _actions_log())):
        try:
            info = os.stat(path)
            stamp.append((path, info.st_mtime_ns, info.st_size))
        except OSError:
            stamp.append((path, 0, 0))
    cached = _counted.get(log)
    if cached and cached[0] == stamp:
        return cached[1]
    total = len(problems(log, limit=10 ** 6))
    _counted[log] = (stamp, total)
    return total


def redact(text):
    """Make a technical message safer to paste in a public report."""
    text = text.replace(config.HOME, "~")
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "<email>", text)
    text = re.sub(r"(?i)(token|secret|password|authorization|code|key)([\"'=: ]+)[^\s\"'&,}]{8,}", r"\1\2<hidden>", text)
    return re.sub(r"\b[A-Za-z0-9_-]{32,}\b", "<id>", text)


def last_problem(log):
    """A plain sentence about the latest known error in an rclone log, or ""."""
    for line in reversed(read_tail(log, 20_000)):
        if "ERROR" in line or "CRITICAL" in line or "Failed" in line:
            key = known(line)
            if key:
                return t(key)
    return ""
