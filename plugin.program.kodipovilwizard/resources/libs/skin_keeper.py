"""What the viewer set in the skin is never lost.

Kodi (21 and 22 alike) writes a skin's settings half a second after a change, from a thread of its own and straight over
the file. If the skin is loaded anew at that very moment, or the power goes, the file cannot be read: Kodi starts with no
settings at all and writes that over the rest. Measured on 27 Dec 2026 with 22.0-RC2 on Windows: 1 of 40 loads of Onyx soon
after a change, and 1 of 5 first starts of Arctic Fuse 3.

The Wizard's watch (host_patch_watch.py) keeps a copy of the last whole file, one for each skin in each profile, and puts
the settings back, once while Kodi runs, when two things are so: Kodi's own log says that it refused the file, and the mark
is gone from what Kodi holds. Somebody who resets the skin's settings keeps it that way, and so does a backup that was
restored: nothing was refused then. A second time while the same Kodi runs is left for its next start (a file beside the
copy says so, and shows what was there), and the good copy stays as it is until then.
"""
import os
import xml.etree.ElementTree as ET

import xbmc
import xbmcgui
import xbmcvfs

MARK = 'POVILKept'
CHILD = 'povilchild'    # (put back like the rest, but never taken away: that is decided at every start and not here)
REFUSED = 'failed to load addon settings from special://profile/addon_data/%s/settings.xml'
TAIL = 4 * 1024 * 1024
QUIET = ('Window.IsActive(home) + !System.HasActiveModalDialog + !Player.HasMedia + System.IdleTime(3) + '
         'String.IsEmpty(Window(home).Property(living.hello))')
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


def whole(path):
    """Is this file one that Kodi finished, with the mark in it?"""
    return (read(path) or {}).get(MARK.lower(), ('', '', ''))[2] == 'true'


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
    """What Kodi is told so that everything is as it was. `now` is the file, and it may say more than Kodi holds: when the
    skin read half of it and it was finished a moment later. So whatever was set is set again."""
    for key, (name, kind, value) in sorted(kept.items()):
        if key == MARK.lower():
            continue
        if kind == 'bool' and value == 'true':
            yield 'Skin.SetBool(%s)' % name
        elif kind == 'string' and value:
            yield 'Skin.SetString(%s,"%s")' % (name, value.replace('\\', '\\\\').replace('"', '\\"'))
        elif key != CHILD and now.get(key, ('', '', value))[2] != value:
            yield 'Skin.Reset(%s)' % name


def keep(path, copy):
    """The copy, whole on the disk before it takes the place of the one before."""
    with open(path, 'rb') as source:
        text = source.read()
    if not text.rstrip().endswith(b'</settings>'):
        return
    os.makedirs(os.path.dirname(copy), exist_ok=True)
    with open(copy + '.new', 'wb') as out:
        out.write(text)
        out.flush()
        os.fsync(out.fileno())
    os.replace(copy + '.new', copy)


def begin(skin):
    """A skin that is about to come, with settings that were laid out for it: a good copy from the first moment on. (Arctic
    Fuse 3 loads itself anew a second after it came the first time, right when Kodi writes its file.)"""
    path = path_of(skin)
    try:
        tree = ET.parse(path)
        rows = [row for row in tree.getroot().iter('setting') if (row.get('id') or '').lower() == MARK.lower()]
        row = rows[0] if rows else ET.SubElement(tree.getroot(), 'setting', id=MARK)
        if row.text != 'true':
            if whole(copy_of(skin)):    # (Kodi once refused the file and began with nothing: look() puts the copy back)
                return
            row.set('type', 'bool')
            row.text = 'true'
            tree.write(path + '.new', encoding='utf-8')
            os.replace(path + '.new', path)
        keep(path, copy_of(skin))
    except (OSError, ET.ParseError):
        pass


def note(path, of=None):
    """The next start of Kodi has settings to put back: the file as it is right after they were lost, so that whatever the
    viewer sets from now on can be told from it. Without `of`: it has done so."""
    try:
        if of:
            with open(path, 'wb') as out, open(of, 'rb') as source:
                out.write(source.read())
        elif os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass


def look():
    """One look, every ten seconds: the file's size and time and one question to Kodi, unless something changed.
    True when settings came back."""
    skin = xbmc.getSkinDir()
    if _reload:
        draw(skin)
    if not skin:
        return False
    path, copy, home = path_of(skin), copy_of(skin), xbmcgui.Window(10000)
    try:
        stat = os.stat(path)
        stamp = (stat.st_size, stat.st_mtime)
    except OSError:
        stamp = None
    counted, once, again = 'povil.skin.refused.' + path, 'povil.skin.back.' + path, copy + '.again'
    if xbmc.getCondVisibility('Skin.HasSetting(%s)' % MARK):        # Kodi holds what the viewer set
        if _seen.get(path) == stamp:
            return False
        if whole(path) or _seen.get(path + '?') == stamp:           # (else it is being written: once more in ten seconds)
            _seen[path] = stamp
            home.setProperty(counted, str(refusals(skin)))
            if whole(path):
                keep(path, copy)
                note(again)
        _seen[path + '?'] = stamp
        return False
    if home.getProperty(once) and os.path.isfile(again):            # (without the mark what is there now never takes the
        return False                                                # good copy's place)
    kept, now, back, count = read(copy), read(path) or {}, [], refusals(skin)
    new = count > int(home.getProperty(counted) or 0)
    home.setProperty(counted, str(count))
    if kept and home.getProperty(once):
        if new:
            note(again, path)
            return False
    elif kept and (new or os.path.isfile(again)):
        lost = read(again)
        if lost:                        # what was set after they were lost is newer than the copy
            # (Kodi writes down every name a window only asks for, as false or empty: that is nothing the viewer set)
            kept.update((key, value) for key, value in now.items()
                        if value != lost.get(key, value[:2] + ('false' if value[1] == 'bool' else '',)))
        back = list(commands(kept, now))
        home.setProperty(once, 'true')
    for command in back:
        xbmc.executebuiltin(command)
    xbmc.executebuiltin('Skin.SetBool(%s)' % MARK)
    if back:
        xbmc.log('[POV IL] Kodi could not read the settings of %s: %d were put back' % (skin, len(back)), xbmc.LOGWARNING)
        _reload[:] = [skin]
    return bool(back)


def draw(skin):
    """The skin is drawn anew with what came back: at a quiet moment on the home screen, and only after Kodi has really
    written it. (A full disk: it is all in Kodi's memory, and a skin that is loaded anew would lose it again.)"""
    if skin == _reload[0] and not xbmc.getCondVisibility(QUIET):
        return
    if skin == _reload.pop() and whole(path_of(skin)):
        xbmc.executebuiltin('ReloadSkin()')
