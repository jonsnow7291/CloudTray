"""Progress of downloads and uploads on a mount, read from rclone's remote-control API (unix socket)."""
import http.client
import json
import shutil
import socket
import subprocess

from .i18n import t
from .util import human_size

MIN_NOTIFY_SIZE = 2_000_000   # smaller files are not worth a notification
NOTIFY_AFTER = 2.0            # seconds a transfer must last before a notification appears


class _UnixConnection(http.client.HTTPConnection):
    def __init__(self, path, timeout):
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self._path)


def rc_call(path, command, params=None, timeout=1.5):
    """POST a command to rclone's rc server over a unix socket. Returns the decoded JSON or None."""
    try:
        conn = _UnixConnection(path, timeout)
        conn.request("POST", "/" + command, body=json.dumps(params or {}),
                     headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        data = json.loads(resp.read() or b"{}")
        conn.close()
        return data if resp.status == 200 else None
    except (OSError, ValueError, http.client.HTTPException):
        return None


def transfers(drive):
    """Transfers in progress on a mount: [{name, size, bytes, percentage, speed, eta, upload}, ...]."""
    stats = rc_call(drive.rc_socket, "core/stats")
    if not stats:
        return []
    if not stats.get("transferring"):
        return []  # idle: the monitor slows down by itself
    queue = (rc_call(drive.rc_socket, "vfs/queue") or {}).get("queue") or []
    uploading = {item.get("name") for item in queue}
    rows = []
    for tr in stats.get("transferring") or []:
        rows.append(dict(name=tr.get("name", "?"), size=int(tr.get("size") or 0), bytes=int(tr.get("bytes") or 0),
                         percentage=int(tr.get("percentage") or 0), speed=float(tr.get("speed") or 0),
                         eta=tr.get("eta"), upload=tr.get("name") in uploading))
    return rows


def eta_text(eta):
    if eta is None:
        return ""
    return t("eta_s", n=int(eta)) if eta < 60 else t("eta_m", n=int(eta) // 60 + 1)


def describe(row):
    """One line like '10 MB / 25 MB · 4 MB/s · 3 s left'."""
    parts = [f"{human_size(row['bytes'])} / {human_size(row['size'])}"]
    if row["speed"] > 0:
        parts.append(t("per_second", size=human_size(row["speed"])))
    eta = eta_text(row["eta"])
    if eta:
        parts.append(eta)
    return " · ".join(parts)


class NotifyTracker:
    """Decides when to show, update and finish a notification for each transfer (pure logic, no I/O)."""

    def __init__(self, min_size=MIN_NOTIFY_SIZE, after=NOTIFY_AFTER):
        self.min_size, self.after = min_size, after
        self.seen = {}  # name -> {"first": time, "shown": bool, "pct": int, "size": int}

    def step(self, rows, now):
        """Returns [(kind, name, pct, text)] with kind in {"update", "done"}."""
        actions, present = [], set()
        for row in rows:
            name = row["name"]
            present.add(name)
            info = self.seen.setdefault(name, {"first": now, "shown": False, "pct": 0, "size": row["size"]})
            info["pct"], info["size"] = row["percentage"], row["size"]
            if row["size"] >= self.min_size and now - info["first"] >= self.after:
                info["shown"] = True
                actions.append(("update", name, row["percentage"], describe(row)))
        for name in list(self.seen):
            if name not in present:
                info = self.seen.pop(name)
                if info["shown"]:
                    actions.append(("done", name, 100, ""))
        return actions


def notify(title, body, pct, replace_id=None, final=False):
    """Plasma notification with a progress bar. Returns its id (to update the same notification)."""
    if not shutil.which("notify-send"):
        return None
    cmd = ["notify-send", "-a", "CloudTray", "-i", "folder-cloud", "-p", "-h", f"int:value:{pct}",
           "-t", "4000" if final else "0"]
    if replace_id:
        cmd += ["-r", str(replace_id)]
    try:
        out = subprocess.run(cmd + [title, body], capture_output=True, text=True, timeout=5).stdout.strip()
        return int(out) if out.isdigit() else replace_id
    except (OSError, subprocess.SubprocessError):
        return replace_id
