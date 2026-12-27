# -*- coding: utf-8 -*-
"""Where an add-on of the build really is.

On Kodi 21 every add-on of the build is in the viewer's own folder (special://home/addons). In the Kodi 22 app the build
is inside the app itself (special://xbmc/addons), and only what was updated since, or chosen by the viewer, is in the
viewer's folder. Kodi takes the higher version of the two, and the viewer's copy when they are equal; so does this.

Python that opens a file of an add-on asks path() instead of xbmcvfs.translatePath. (Texts that Kodi itself reads -- XML,
favourites -- cannot ask: settle() writes the app's copy into them, which is always there. tools/kodi22/build_inside.py
does it for the add-ons inside, live_update.py for an update.) In this folder because POV's hooks import it as well."""
import json
import os
import re

HOME = 'special://home/addons/'
APP = 'special://xbmc/addons/'
MARK = 'special://xbmc/system/povil-inside.json'     # written by tools/kodi22/build_inside.py
_ANY = re.compile(r'special://home/addons/([A-Za-z0-9_.\-]+)/')
_VERSION = re.compile(r'<addon\b[^>]*?\sversion\s*=\s*["\']([^"\']+)["\']', re.S)
_bundle = None


def _disk(where, translate=None):
    if translate is None:
        import xbmcvfs
        translate = xbmcvfs.translatePath
    return translate(where)


def bundle():
    """What the app carries: {'build': ..., 'addons': {id: version}, ...}; {} where the build is not inside."""
    global _bundle
    if _bundle is None:
        try:
            with open(_disk(MARK), encoding='utf-8') as source:
                _bundle = json.load(source)
        except Exception:                               # Kodi 21; a tool or a test, without Kodi
            _bundle = {}
    return _bundle


def inside():
    """Is this the app that carries the build inside?"""
    return bool(bundle())


def version(folder):
    """The version in an add-on's folder, '' when there is no add-on in it."""
    try:
        with open(os.path.join(folder, 'addon.xml'), 'rb') as source:
            found = _VERSION.search(source.read(65536).decode('utf-8', 'replace'))
        return found.group(1) if found else ''
    except OSError:
        return ''


def newer(a, b):
    """Is version a higher than b, as Kodi counts? (0.5.110.1 after 0.5.110, 1.2a after 1.2, 2.0.0~alpha3 before 2.0.0)"""
    def key(text):
        found = [(2, int(p), '') if p.isdigit() else (0, 0, '') if p == '~' else (1, 1, p.lower())
                 for p in re.findall(r'\d+|[A-Za-z]+|~', text or '')]
        return found + [(1, 0, '')]
    return key(a) > key(b)


def _in_app(ident, translate=None):
    """Does Kodi use the app's own copy of this add-on?"""
    own = bundle().get('addons', {}).get(ident)
    if not own:
        return False
    theirs = version(_disk(HOME + ident, translate))
    return not theirs or newer(own, theirs)


def special(path, translate=None):
    """'special://home/addons/<id>/...' as it is, or in the app when that is the copy Kodi uses."""
    if path.startswith(HOME) and inside():
        if _in_app(path[len(HOME):].split('/', 1)[0], translate):
            return APP + path[len(HOME):]
    return path


def path(where, translate=None):
    """The file or folder on the disk of a special://home/addons/<id>/... address."""
    return _disk(special(where, translate), translate)


def addon(ident, *parts):
    """The folder of an add-on, or a file in it."""
    return os.path.join(path(HOME + ident), *parts)


def under(addons, ident):
    """<addons>/<ident>, for code that is handed the add-ons folder."""
    return _disk(APP + ident) if inside() and _in_app(ident) else os.path.join(addons, ident)


def settle(text, but=None, carried=None):
    """A text that Kodi reads by itself with every add-on that the app carries addressed there. `but`: the add-on the
    text belongs to, when it is on its way to the viewer's folder. `carried`: for the builder, which has no app yet."""
    carried = bundle().get('addons', {}) if carried is None else carried
    return _ANY.sub(lambda found: APP + found.group(1) + '/' if found.group(1) in carried and found.group(1) != but
                    else found.group(0), text)
