"""A "offline" shortcut in the side panel of Dolphin and KDE file dialogs (~/.local/share/user-places.xbel).

The file is edited as text, only inside our own <bookmark>, so nothing else in it can be altered.
"""
import os
import re
from urllib.parse import quote
from xml.sax.saxutils import escape, quoteattr

from . import config

PLACES = f"{config.HOME}/.local/share/user-places.xbel"


def _href(path):
    return quoteattr("file://" + quote(path))


def add(path, title, places=None):
    places = places or PLACES
    try:
        with open(places, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return False  # not a KDE desktop
    href = _href(path)
    if f"href={href}" in text or "</xbel>" not in text:
        return False
    entry = (f' <bookmark href={href}>\n  <title>{escape(title)}</title>\n  <info>\n'
             '   <metadata owner="http://freedesktop.org">\n    <bookmark:icon name="folder-download"/>\n'
             '   </metadata>\n  </info>\n </bookmark>\n')
    head, tail = text.rsplit("</xbel>", 1)
    _write(places, head + entry + "</xbel>" + tail)
    return True


def remove(path, places=None):
    places = places or PLACES
    try:
        with open(places, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return False
    pattern = rf"[ \t]*<bookmark href={re.escape(_href(path))}>.*?</bookmark>\n?"
    new = re.sub(pattern, "", text, count=1, flags=re.S)
    if new == text:
        return False
    _write(places, new)
    return True


def _write(places, text):
    tmp = places + ".cloudtray"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, places)


def update(drives):
    """One shortcut per mount that has offline folders; none for the others."""
    from .i18n import t
    from .offline import parent_of
    for mount in (d for d in drives if d.mode == "mount"):
        folder = mount.local + "-offline"
        if any(parent_of(d, drives) is mount for d in drives):
            add(folder, t("place_offline", name=mount.name))
        else:
            remove(folder)
