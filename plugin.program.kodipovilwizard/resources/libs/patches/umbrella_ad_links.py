# -*- coding: utf-8 -*-
"""Umbrella plays AllDebrid's links that carry no file extension (Wizard 0.5.56).

A viewer, 4 Dec 2026: Umbrella with AllDebrid stopped working the day before. Another developer reported the cause
on Umbrella's GitHub the same day: AllDebrid's link/unlock now answers with a download link that has no file name in
it. The name still comes in the same answer, as "filename". Umbrella plays a resolved link only if the link itself
holds a video extension, with TorBox and Plex links let through by name. Every AllDebrid source therefore ends in
"Playback not supported". This happens in Umbrella's source list, its autoplay and the next episode's pre-resolve.
POV is not affected, because it judges AllDebrid's files by their names, not their links.

Umbrella's test is `any(x in url.lower() for x in video_extensions)`, with the list being a module global of its
sources.py. When AllDebrid has just named a video file, exactly that link (lower case) is added to that list. The
test then passes for that link and for no other. The link Kodi plays is not changed: no header, no probing.

What counts:
- Only a link AllDebrid's own answer names as a video file (by the filename's extension), and only an http(s) link
  with a host, no credentials, no spaces or control characters and a valid port.
- A link that already passes is left alone.
- The last few admitted links stay, because the next episode's pre-resolve runs while one plays.
- Umbrella keeps the links it unlocks for its AllDebrid cloud for 48 hours, so a cloud play may never ask AllDebrid
  again. Those links are kept as hashes in a small file, never as links, for 50 hours.
"""
import hashlib
import json
import os
import sys
import threading
import time

try:
    from urllib.parse import urlsplit
except ImportError:  # pragma: no cover (Python 2 Kodi)
    from urlparse import urlsplit

SOURCES_MODULE = 'resources.lib.modules.sources'
KEEP = 8                     # admitted links kept in Umbrella's list
STORE_NAME = 'umbrella_ad_links.json'
STORE_TTL = 50 * 3600        # Umbrella caches its AllDebrid cloud links 48 h
STORE_MAX = 200

# Video containers a name may end with; also needed in Umbrella's own list (what Kodi says it plays on the device)
VIDEO = ('.mkv', '.mp4', '.m4v', '.avi', '.mov', '.wmv', '.ts', '.m2ts', '.mts', '.m2t', '.webm', '.mpg', '.mpeg',
         '.flv', '.vob', '.ogv', '.3gp', '.divx', '.xvid', '.asf', '.f4v', '.mk3d', '.m2v', '.wtv', '.trp', '.tp',
         '.rmvb', '.rm', '.avc', '.h264', '.evo')

_admitted = []
_lock = threading.Lock()


def link_ok(link):
    """An http(s) link with a host, no credentials, no whitespace or control characters, a valid port."""
    if not isinstance(link, str) or not link.lower().startswith(('https://', 'http://')):
        return False
    if any(ord(c) < 33 or ord(c) == 127 for c in link):
        return False
    try:
        parts = urlsplit(link)
        parts.port  # raises ValueError on a bad port
    except ValueError:
        return False
    if not parts.hostname or '@' in parts.netloc or '\\' in link:
        return False
    return parts.port is None or 0 < parts.port < 65536


def video_name(name, extensions):
    """The filename's extension when it is a video container Umbrella's list knows too."""
    if not isinstance(name, str):
        return ''
    ext = os.path.splitext(name.strip().lower())[1]
    return ext if ext in VIDEO and ext in extensions else ''


def umbrella_extensions(modules=None):
    """Umbrella's own list (the global its playability test reads), or None when sources.py is not loaded."""
    module = (sys.modules if modules is None else modules).get(SOURCES_MODULE)
    extensions = getattr(module, 'video_extensions', None)
    return extensions if isinstance(extensions, list) else None


def _let_through(extensions, low):
    with _lock:
        if low in _admitted:
            _admitted.remove(low)
        _admitted.append(low)
        if low not in extensions:
            extensions.append(low)
        while len(_admitted) > KEEP:
            old = _admitted.pop(0)
            while old in extensions:
                extensions.remove(old)


def admit(response, modules=None, store=None):
    """AllDebrid's link/unlock answer: let its link through Umbrella's test when it names a video file.

    True when the link passes Umbrella's test now (already did, or admitted here)."""
    try:
        link, name = response.get('link'), response.get('filename')
    except AttributeError:
        return False
    extensions = umbrella_extensions(modules)
    if extensions is None or not link_ok(link):
        return False
    low = link.lower()
    if low in _admitted:  # unlocked again: kept as the newest
        _let_through(extensions, low)
        return True
    if any(x in low for x in extensions):
        return True
    if not video_name(name, extensions):
        return False
    _let_through(extensions, low)
    try:
        remember(low, store)
    except Exception:
        pass
    return True


def readmit(link, modules=None, store=None):
    """A link Umbrella's AllDebrid cloud took from its own cache: through again if AllDebrid named it a video file."""
    extensions = umbrella_extensions(modules)
    if extensions is None or not link_ok(link):
        return False
    low = link.lower()
    if any(x in low for x in extensions):
        return True
    try:
        known = _digest(low) in _read(store)
    except Exception:
        known = False
    if known:
        _let_through(extensions, low)
    return known


def _digest(low):
    return hashlib.sha256(low.encode('utf-8')).hexdigest()[:32]


def _store_path():
    import xbmcvfs
    return os.path.join(xbmcvfs.translatePath('special://profile/addon_data/plugin.program.kodipovilwizard/'),
                        STORE_NAME)


def _read(store=None, now=None):
    path = store or _store_path()
    now = time.time() if now is None else now
    try:
        with open(path, encoding='utf-8') as handle:
            data = json.load(handle)
    except (IOError, OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, (int, float)) and v > now}


def remember(low, store=None, now=None):
    """Keep the link's hash for 50 h (a cloud link Umbrella serves from its cache later)."""
    path = store or _store_path()
    now = time.time() if now is None else now
    with _lock:
        data = _read(path, now)
        data[_digest(low)] = now + STORE_TTL
        if len(data) > STORE_MAX:
            data = dict(sorted(data.items(), key=lambda item: item[1])[-STORE_MAX:])
        folder = os.path.dirname(path)
        if folder and not os.path.isdir(folder):
            os.makedirs(folder)
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as handle:
            json.dump(data, handle)
        os.replace(tmp, path)
