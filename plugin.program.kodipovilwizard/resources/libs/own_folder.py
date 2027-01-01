# -*- coding: utf-8 -*-
"""Windows: the app keeps everything in its own folder (portable_data), and Kodi looks there only when it is started with "-p".

The installer's shortcuts do that. Whoever starts kodi.exe in another way (the running app pinned to the taskbar, an older Kodi's
shortcut that Windows led to the new one) gets the app on the folder of an ordinary Kodi, %APPDATA%\\Kodi: another skin, no
accounts, "no build is installed". And the first start there took the add-ons that the app carries out of that folder, so the Kodi
that lives in it was left without POV (two viewers, 1 Jan 2027). So the app opens again where it belongs, and the shortcuts that
lead to it get what they lack.

This is the first thing of the Wizard's service, before its settings and its texts are read: nothing of the Wizard is used here."""
import os
import struct

import xbmc
import xbmcvfs

from resources.libs.patches import povil_place

SENT = 'POVIL_OWN_FOLDER'       # in the surroundings of the app that was opened from here: once is enough
TITLE = 'Kodi POV IL 22'
BY_HAND = 'הבילד נפתח שלא מהקיצור שלו, ולכן הוא נראה ריק.[CR]סגרו אותו ופתחו אותו מהקיצור Kodi POV IL 22 שעל שולחן העבודה.'


def say(text, level=xbmc.LOGINFO):
    xbmc.log('[Kodi POV IL] [OwnFolder] ' + text, level)


def strayed():
    """Is this the app, open on a folder that is not its own?"""
    if os.name != 'nt' or not povil_place.inside():
        return False
    own, here = (xbmcvfs.translatePath(place) for place in ('special://xbmc/portable_data/', 'special://home/'))
    try:
        if os.path.samefile(own, here):
            return False
    except OSError:             # (it has none yet)
        pass
    return os.path.normcase(os.path.realpath(own)) != os.path.normcase(os.path.realpath(here))


def surroundings(**more):
    """What a program that is started from here gets to know: nothing of this Kodi's Python."""
    return dict({name: value for name, value in os.environ.items() if not name.upper().startswith(('PYTHON', 'KODI_', 'SSL_'))}, **more)


def program():
    return os.path.join(xbmcvfs.translatePath('special://xbmc/'), 'kodi.exe')


def go_home():
    """The app opens anew on its own folder, and this one is gone at once: a Kodi that closes writes its settings into the folder it is on,
    and those that equal the app's own would be back at Kodi's there (English, Estuary; SettingsManager.cpp). True: this is not the app's
    folder, and nothing else of the build may begin here."""
    if not strayed():
        return False
    say('open on %s' % ('the folder of an ordinary Kodi' if 'portable_data' not in xbmcvfs.translatePath('special://home/') else 'the folder of another Kodi'),
        xbmc.LOGWARNING)
    mend()
    try:
        if os.environ.get(SENT):
            raise OSError('it was opened with "-p" and came here again')
        import subprocess
        other = subprocess.Popen('"%s" -p' % program(), cwd=os.path.dirname(program()), env=surroundings(**{SENT: '1'}), close_fds=True,
                                 creationflags=0x00000008 | 0x00000200)          # (on its own)
        try:
            ended = other.wait(2)
            if ended:                   # (0: the app is open on its own folder already, and there is one of it at a time)
                raise OSError('it ended at once: %s' % ended)
        except subprocess.TimeoutExpired:
            pass
    except OSError as error:
        say('it does not open on its own folder: %s' % error, xbmc.LOGERROR)
        import xbmcgui
        xbmcgui.Dialog().ok(TITLE, BY_HAND)
    os.kill(os.getpid(), 15)            # (on Windows: the system ends it; after the words as well, or it would write its settings here)
    return True


# ---------------------------------------------------------------- the shortcuts
def with_folder(data):
    """A shortcut of Windows ([MS-SHLLINK]) that hands "-p" on as well. None: it does already, or it is no shortcut."""
    try:
        if data[:4] != b'\x4c\0\0\0':
            return None
        flags, at = struct.unpack_from('<I', data, 20)[0], 76
        if flags & 1:                                               # where it leads, as Windows' own list
            at += 2 + struct.unpack_from('<H', data, at)[0]
        if flags & 2:                                               # and as a path
            at += struct.unpack_from('<I', data, at)[0]
        wide, code = (2, 'utf-16-le') if flags & 128 else (1, 'latin-1')
        end = at
        for bit in (4, 8, 16, 32):                                  # its name, the way to it, the folder it starts in, what it hands on
            at = end
            if flags & bit:
                end = at + 2 + wide * struct.unpack_from('<H', data, at)[0]
        if end > len(data):
            return None
        words = data[at + 2:end].decode(code)
        if {'-p', '--portable'} & set(words.split()):
            return None
        words = (words + ' -p').strip()
        return data[:20] + struct.pack('<I', flags | 32) + data[24:at] + struct.pack('<H', len(words)) + words.encode(code) + data[end:]
    except (struct.error, UnicodeDecodeError):
        return None


def _places():
    """Where somebody has shortcuts: the taskbar and the Start menu's pins, the Start menu, the desktop."""
    roaming = os.environ.get('APPDATA') or ''
    if roaming:
        yield os.path.join(roaming, 'Microsoft', 'Internet Explorer', 'Quick Launch'), True
        yield os.path.join(roaming, 'Microsoft', 'Windows', 'Start Menu', 'Programs'), True
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as key:
            yield os.path.expandvars(winreg.QueryValueEx(key, 'Desktop')[0]), False
    except (ImportError, OSError):
        pass


def mend(places=None, leads=None):
    """The shortcuts that lead to this app and would open it on another folder. Returns how many were put right."""
    leads, count = (leads or program()).lower(), 0
    marks = leads.encode('utf-16-le', 'ignore'), leads.encode('ascii', 'ignore')
    for folder, deep in (_places() if places is None else places):
        for here, folders, names in os.walk(folder):
            if not deep:
                folders[:] = []
            for path in (os.path.join(here, name) for name in names if name.lower().endswith('.lnk')):
                try:
                    with open(path, 'rb') as source:
                        data = source.read(1 << 20)
                    new = with_folder(data) if any(mark in data.lower() for mark in marks) else None
                    if new is None:
                        continue
                    with open(path + '.povil-tmp', 'wb') as out:
                        out.write(new)
                    os.replace(path + '.povil-tmp', path)
                    count += 1
                except OSError as error:
                    say('a shortcut stays as it is: %s' % type(error).__name__, xbmc.LOGWARNING)
    if count:
        say('%d shortcuts open the app on its own folder now' % count)
    return count
