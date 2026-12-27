# -*- coding: utf-8 -*-
"""Where an add-on of the build really is.

On Kodi 21 every add-on of the build is in the viewer's own folder (special://home/addons). In the Kodi 22 app the build
is inside the app itself (special://xbmc/addons), and only what was updated since, or chosen by the viewer, is in the
viewer's folder. Kodi takes the higher version of the two; the Wizard removes a copy of the viewer's that the app has
overtaken (inside_app.py), so: the viewer's copy when there is one, else the app's.

Python that opens a file of an add-on asks path() instead of xbmcvfs.translatePath. (Texts that Kodi itself reads -- XML,
favourites -- cannot ask; tools/kodi22/build_inside.py writes the right place into them.) In this folder because POV's
hooks import it as well."""
import os
import re

HOME = 'special://home/addons/'
APP = 'special://xbmc/addons/'
MARK = 'special://xbmc/system/povil-inside.json'     # written by tools/kodi22/build_inside.py
_ANY = re.compile(r'special://home/addons/([A-Za-z0-9_.\-]+)/')
_inside = None


def _disk(where):
    import xbmcvfs
    return xbmcvfs.translatePath(where)


def inside():
    """Is this the app that carries the build inside?"""
    global _inside
    if _inside is None:
        try:
            _inside = os.path.isfile(_disk(MARK))
        except ImportError:                             # a tool or a test, without Kodi
            _inside = False
    return _inside


def special(path):
    """'special://home/addons/<id>/...' as it is, or in the app when only the app has that add-on."""
    if path.startswith(HOME) and inside():
        addon = path[len(HOME):].split('/', 1)[0]
        if (addon and not os.path.isfile(os.path.join(_disk(HOME + addon), 'addon.xml'))
                and os.path.isfile(os.path.join(_disk(APP + addon), 'addon.xml'))):
            return APP + path[len(HOME):]
    return path


def path(where):
    """The file or folder on the disk of a special://home/addons/<id>/... address."""
    return _disk(special(where))


def addon(ident, *parts):
    """The folder of an add-on, or a file in it."""
    return os.path.join(path(HOME + ident), *parts)


def under(addons, ident):
    """<addons>/<ident>, for code that is handed the add-ons folder: the app's copy when that folder has none."""
    own = os.path.join(addons, ident)
    if not os.path.isdir(own) and inside():
        app = _disk(APP + ident)
        if os.path.isdir(app):
            return app
    return own


def settle(text):
    """A text that Kodi reads by itself (favourites, XML) with every add-on's address where the add-on is now."""
    return _ANY.sub(lambda found: special(found.group(0)), text) if inside() else text
