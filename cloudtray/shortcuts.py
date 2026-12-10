"""Google Drive does not tell the mount about changes made inside the folder a shortcut points to, so what the
mount listed stays until its directory cache expires. Every few minutes the cached listing of each shortcut
folder is dropped (a cheap call, no listing); the next time someone opens it, it is read again from the cloud."""
import json
import os

from . import config, downloads
from .util import sh

SHORTCUT = "application/vnd.google-apps.shortcut"
FOLDER = "application/vnd.google-apps.folder"
_ALIVE = " and trashed = false"


def _query(d, text, timeout=60):
    """What the Drive API finds for `text`, or None if rclone failed."""
    result = sh("rclone", "backend", "query", d.remote, text, *d.rclone_flags, timeout=timeout)
    if result.returncode != 0:
        return None
    try:
        return json.loads(result.stdout or "[]")
    except ValueError:
        return None


def _cache_file(d):
    return f"{config.STATE_DIR}/{d.id}.shortcuts.json"


def _load(d):
    try:
        with open(_cache_file(d)) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _paths_below_folders(deeper, folders, root):
    """Path of each shortcut that sits inside a folder, from the names and parents of every folder.

    Left out: the ones inside a folder that does not hang from the drive's root (shared with you, for example),
    since the mount does not show them there. `root` is the id of the root when it is known."""
    names = {f["id"]: (f.get("name", ""), (f.get("parents") or [None])[0]) for f in folders}
    paths = {}
    for s in deeper:
        parts, parent = [s["name"]], (s.get("parents") or [None])[0]
        while parent in names and len(parts) < 64:
            name, parent = names[parent]
            parts.append(name)
        if root is None or parent == root:
            paths[s["id"]] = "/".join(reversed(parts))
    return paths


def folder_shortcuts(d):
    """Paths, inside the mount, of the shortcuts that point to a folder. None if the cloud could not be asked."""
    found = _query(d, f"mimeType = '{SHORTCUT}'{_ALIVE}")
    if found is None:
        return None
    found = [s for s in found if (s.get("shortcutDetails") or {}).get("targetMimeType") == FOLDER]
    known = _load(d)
    key = lambda s: f"{s['id']}|{s['name']}|{(s.get('parents') or [''])[0]}"
    missing = [s for s in found if key(s) not in known]
    if missing:
        at_top = _query(d, f"mimeType = '{SHORTCUT}' and 'root' in parents{_ALIVE}")
        if at_top is None:
            return None
        top_ids = {s["id"] for s in at_top}
        root = (at_top[0].get("parents") or [None])[0] if at_top else None
        deeper = [s for s in missing if s["id"] not in top_ids]
        resolved = {s["id"]: s["name"] for s in missing if s["id"] in top_ids}
        if deeper:  # the one expensive call: every folder of the drive, only when a shortcut is new or moved
            folders = _query(d, f"mimeType = '{FOLDER}'{_ALIVE}", timeout=300)
            if folders is None:
                return None
            resolved.update(_paths_below_folders(deeper, folders, root))
        known.update({key(s): resolved.get(s["id"]) for s in missing})  # None: not reachable from the mount
        os.makedirs(config.STATE_DIR, exist_ok=True)
        known = {k: known[k] for k in (key(s) for s in found)}  # forget the shortcuts that are gone
        with open(_cache_file(d), "w") as f:
            json.dump(known, f)
    return [known[key(s)] for s in found if known[key(s)]]


def forget(d):
    """Drop the cached listing of every shortcut folder of a Google Drive mount. Returns how many."""
    if "--drive-skip-shortcuts" in d.rclone_flags or d.remote != d.base_remote:
        return 0  # shortcuts are not shown, or the paths would be relative to a subfolder
    count = 0
    for path in folder_shortcuts(d) or []:
        if downloads.rc_call(d.rc_socket, "vfs/forget", {"dir": path}, timeout=10) is not None:
            count += 1
    return count
