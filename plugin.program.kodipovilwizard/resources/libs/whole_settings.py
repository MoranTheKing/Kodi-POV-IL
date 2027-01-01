# -*- coding: utf-8 -*-
"""An add-on's settings.xml that was cut off while Kodi wrote it (the power went, a full disk).

Kodi writes that file in place. When it cannot read it, it says so at every question, answers with nothing, and never writes the
file again: the add-on forgets whatever it is told, for ever. The Wizard's own was like that at a viewer (1 Jan 2027): "no build is
installed" at every start. So a file like that is put aside, and the settings that stand in it whole come back.

Nothing of the Wizard is used here: its own file is the first that is looked at, before anything reads it."""
import os
import re

import xbmc
import xbmcvfs

OWN = 'plugin.program.kodipovilwizard'
ASIDE = '.broken'
_WHOLE = re.compile(rb'<setting\b[^<>]*?(?:/>|>[^<>]*</setting>)')


def broken(data):
    """Is that what was left of Kodi's file? (A file that is only unusual is Kodi's business.)"""
    text = data.strip(b'\0 \t\r\n\xef\xbb\xbf')
    return not text or not (text.endswith(b'</settings>') or re.search(rb'<settings\b[^<>]*/>$', text)) and not text.endswith(b'-->')


def _read(path):
    try:
        with open(path, 'rb') as source:
            return source.read()
    except OSError:
        return None


def mend(path, wait=lambda: xbmc.sleep(1000)):
    """True: it was broken and can be read again."""
    data = _read(path)
    if data is None or not broken(data):
        return False
    wait()                          # (or is Kodi just writing it?)
    if _read(path) != data:
        return False
    kept = _WHOLE.findall(data)
    try:
        os.replace(path, path + ASIDE)
        if kept:
            with open(path + '.povil-tmp', 'wb') as out:
                out.write(b'<settings version="2">\n    ' + b'\n    '.join(kept) + b'\n</settings>\n')
            os.replace(path + '.povil-tmp', path)
    except OSError as error:
        xbmc.log('[Kodi POV IL] [Settings] %s' % type(error).__name__, xbmc.LOGWARNING)
        return False
    xbmc.log('[Kodi POV IL] [Settings] the settings of %s were cut off: %d of them are back' % (os.path.basename(os.path.dirname(path)), len(kept)), xbmc.LOGWARNING)
    return True


def own():
    return mend(os.path.join(xbmcvfs.translatePath('special://profile/addon_data/'), OWN, 'settings.xml'))


def others():
    """All the rest of this profile's, when there is time."""
    folder = xbmcvfs.translatePath('special://profile/addon_data/')
    return [name for name in sorted(os.listdir(folder)) if mend(os.path.join(folder, name, 'settings.xml'))] if os.path.isdir(folder) else []
