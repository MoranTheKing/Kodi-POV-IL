"""What the viewer set in the skin is never lost.

Kodi (21 and 22 alike) writes a skin's settings half a second after a change, from a thread of its own and straight over
the file. If the skin is loaded anew at that very moment, or the power goes, the file cannot be read: Kodi starts with no
settings at all and writes that over the rest. Measured on 27 Dec 2026 with 22.0-RC2 on Windows: 1 of 40 loads of Onyx soon
after a change, and 1 of 5 first starts of Arctic Fuse 3.

The Wizard's watch (host_patch_watch.py) keeps a copy of the last whole file, one for each skin in each profile, and puts
the settings back when two things are so: Kodi's own log says that it refused the file, and the mark in it is gone. Somebody
who resets the skin's settings keeps it that way (the names stay in the file then), and so does a backup that was restored.
"""
import os
import xml.etree.ElementTree as ET

import xbmc
import xbmcgui
import xbmcvfs

MARK = 'POVILKept'
REFUSED = 'failed to load addon settings from special://profile/addon_data/%s/settings.xml'
TAIL = 4 * 1024 * 1024
_seen = {}          # path: the size and the time of the file that was dealt with last
_reload = []        # the skin that waits to be drawn anew


def path_of(skin):
    return xbmcvfs.translatePath('special://profile/addon_data/%s/settings.xml' % skin)


def copy_of(skin):
    return xbmcvfs.translatePath('special://profile/addon_data/plugin.program.kodipovilwizard/skin_settings/%s.xml' % skin)


def read(path):
    """{name in small letters: (name, type, value)}; None for a file that is not there, is cut, or is being written."""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return None
    return {n.get('id').lower(): (n.get('id'), n.get('type'), n.text or '') for n in root.iter('setting') if n.get('id')}


def refusals(skin):
    """How many times Kodi has refused this skin's file since it was opened."""
    try:
        with open(os.path.join(xbmcvfs.translatePath('special://logpath/'), 'kodi.log'), 'rb') as log:
            log.seek(0, os.SEEK_END)
            log.seek(max(0, log.tell() - TAIL))
            return log.read().count((REFUSED % skin).encode('utf-8'))
    except OSError:
        return 0


def commands(kept, now):
    """What Kodi is told so that everything is as it was."""
    for key, (name, kind, value) in sorted(kept.items()):
        if key == MARK.lower() or value == now.get(key, ('', '', ''))[2]:
            continue
        if kind == 'bool' and value == 'true':
            yield 'Skin.SetBool(%s)' % name
        elif kind == 'string' and value:
            yield 'Skin.SetString(%s,"%s")' % (name, value.replace('\\', '\\\\').replace('"', '\\"'))
        elif key in now:
            yield 'Skin.Reset(%s)' % name


def look():
    """One look, every ten seconds: nothing but the file's size and time, unless they changed. True when settings came back."""
    skin = xbmc.getSkinDir()
    if _reload:
        draw(skin)
    path = path_of(skin)
    try:
        stat = os.stat(path)
    except OSError:
        return False
    stamp = (stat.st_size, stat.st_mtime)
    if not skin or _seen.get(path) == stamp:
        return False
    now, home, name = read(path), xbmcgui.Window(10000), 'povil.skin.refused.' + skin
    if now is None and _seen.get(path + '?') != stamp:
        _seen[path + '?'] = stamp           # perhaps it is being written: once more in ten seconds
        return False
    now, copy = now or {}, copy_of(skin)
    if now.get(MARK.lower(), ('', '', ''))[2] == 'true':
        with open(path, 'rb') as source:
            text = source.read()
        if text.rstrip().endswith(b'</settings>'):
            os.makedirs(os.path.dirname(copy), exist_ok=True)
            with open(copy + '.new', 'wb') as out:
                out.write(text)
            os.replace(copy + '.new', copy)
            _seen[path] = stamp
        return False
    kept, back = read(copy) or {}, []
    if MARK.lower() in kept and MARK.lower() not in now:
        count = refusals(skin)
        if count > int(home.getProperty(name) or 0):
            back = list(commands(kept, now))
        home.setProperty(name, str(count))
    for command in back:
        xbmc.executebuiltin(command)
    xbmc.executebuiltin('Skin.SetBool(%s)' % MARK)
    if back:
        xbmc.log('[POV IL] Kodi could not read the settings of %s: %d were put back' % (skin, len(back)), xbmc.LOGWARNING)
        _reload[:] = [skin]
    return bool(back)


def draw(skin):
    """The skin is drawn anew with what came back, ten seconds later (long after Kodi has written it), and not over a film."""
    if skin == _reload[0] and xbmc.getCondVisibility('System.HasActiveModalDialog | Window.IsActive(fullscreenvideo)'):
        return
    if skin == _reload.pop():
        xbmc.executebuiltin('ReloadSkin()')
