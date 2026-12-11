"""Short history of what happened on a mount: files downloaded, uploaded or freed."""
import json
import os
import time

from . import config
from .i18n import t
from .util import human_size, is_temporary

KEEP = 100
MARKS = {"downloaded": "⬇", "uploaded": "⬆", "freed": "☁", "restored": "↩"}


def _path(drive):
    return f"{config.STATE_DIR}/{drive.id}.activity"


def _read(drive):
    try:
        with open(_path(drive)) as f:
            return f.read().splitlines()
    except OSError:
        return []


def record(drive, kind, name, size=0):
    if is_temporary(name):
        return
    lines = _read(drive)[-(KEEP - 1):]
    lines.append(json.dumps({"time": time.time(), "kind": kind, "name": name, "size": size}))
    os.makedirs(config.STATE_DIR, exist_ok=True)
    with open(_path(drive), "w") as f:
        f.write("\n".join(lines) + "\n")


def clear(drive):
    try:
        os.remove(_path(drive))
    except OSError:
        pass


def entries(drive, limit=10):
    """Newest first: [{"time", "kind", "name", "size"}] without the temporary files and the damaged lines."""
    out = []
    for line in reversed(_read(drive)):
        try:
            e = json.loads(line)
            if is_temporary(e.get("name", "")) or e["kind"] not in MARKS:
                continue
            out.append({"time": float(e["time"]), "kind": e["kind"], "name": e["name"], "size": e.get("size") or 0})
        except (ValueError, KeyError, TypeError):
            continue
        if len(out) == limit:
            break
    return out


def recent(drive, limit=10):
    """Newest first, one ready-to-show line per event."""
    out = []
    for e in entries(drive, limit):
        when = time.strftime("%d/%m %H:%M", time.localtime(e["time"]))
        size = f" · {human_size(e['size'])}" if e["size"] else ""
        out.append(f"{MARKS[e['kind']]} {t('act_' + e['kind'])}: {e['name']}{size} · {when}")
    return out
