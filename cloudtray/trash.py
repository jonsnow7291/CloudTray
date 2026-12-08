"""Files in the Google Drive trash: list them and bring one back.

rclone can only "untrash" whole folders (everything in them), so a single file is recovered by copying it back from
the trash by its ID. The entry stays in the trash until Drive empties it.
"""
import json
import os
import subprocess

from . import config
from .offline import MARKER
from .util import is_temporary


def _rclone(d, *args):
    return subprocess.run(["rclone", *args, *d.rclone_flags], capture_output=True, text=True, timeout=600)


class TrashError(Exception):
    pass


def _restored_file(d):
    return f"{config.STATE_DIR}/{d.id}.restored"


def restored_ids(d):
    """Trash entries already brought back: Drive keeps them, so they are hidden from the list."""
    try:
        with open(_restored_file(d)) as f:
            return set(f.read().split())
    except OSError:
        return set()


def listing(d, run=_rclone):
    """Trashed files, most recently modified first: [{path, id, size, modified}]."""
    result = run(d, "lsjson", "-R", "--files-only", "--fast-list", "--drive-trashed-only", d.base_remote)
    if result.returncode != 0:
        raise TrashError((result.stderr.strip().splitlines() or ["rclone error"])[-1])
    done = restored_ids(d)
    files = [dict(path=e["Path"], id=e["ID"], size=e["Size"], modified=e.get("ModTime", "")[:10])
             for e in json.loads(result.stdout)
             if not is_temporary(e["Path"]) and os.path.basename(e["Path"]) != MARKER and e["ID"] not in done]
    return sorted(files, key=lambda f: f["modified"], reverse=True)


def free_name(path, exists, word):
    """`path`, or "name (word).ext" if something is already there: restoring never overwrites."""
    stem, ext = os.path.splitext(path)
    candidate, n = path, 1
    while exists(candidate):
        candidate = f"{stem} ({word}{'' if n == 1 else f' {n}'}){ext}"
        n += 1
    return candidate


def restore(d, item, word, run=_rclone):
    """Copy one trashed file back to where it was. Returns the path it was restored to."""
    def exists(path):
        found = run(d, "lsjson", "--stat", d.base_remote + path)
        return found.returncode == 0 and found.stdout.strip() not in ("", "null")

    target = free_name(item["path"], exists, word)
    result = run(d, "backend", "copyid", d.base_remote, item["id"], d.base_remote + target)
    if result.returncode != 0:
        raise TrashError((result.stderr.strip().splitlines() or ["rclone error"])[-1])
    os.makedirs(config.STATE_DIR, exist_ok=True)
    with open(_restored_file(d), "a") as f:
        f.write(item["id"] + "\n")
    return target
