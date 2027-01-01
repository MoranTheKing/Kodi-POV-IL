# -*- coding: utf-8 -*-
"""Windows: the app keeps everything in its own folder (portable_data), and Kodi looks there only when it is started with "-p".

The installer's shortcuts do that. Whoever starts kodi.exe in another way (the running app pinned to the taskbar, an older Kodi's
shortcut that Windows led to the new one) gets the app on the folder of an ordinary Kodi, %APPDATA%\\Kodi: another skin, no
accounts, "no build is installed". And the first start there took the add-ons that the app carries out of that folder, so the Kodi
that lives in it was left without POV (two viewers, 1 Jan 2027). So the app opens again where it belongs, and the shortcuts that
lead to it get what they lack. Its settings are put right as well: Kodi 22 writes them anew before any add-on runs.

This is the first thing of the Wizard's service, before its settings and its texts are read: nothing of the Wizard is used here."""
import json
import os
import re
import struct
import zipfile
from xml.sax.saxutils import escape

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
    try:
        as_it_was()
    except Exception as error:          # (whatever it is: this Kodi must not stay open here)
        say('its settings stay as they are: %s: %s' % (type(error).__name__, error), xbmc.LOGERROR)
    os.kill(os.getpid(), 15)            # (on Windows: the system ends it; after the words as well, or it would write its settings here)
    return True


# ---------------------------------------------------------------- the settings of the Kodi that lives in that folder
_AT_DEFAULT = re.compile(r'<setting id="([^"]+)" default="true"(?:\s*/>|>([^<]*)</setting>)')


def _words(value, like=''):
    if isinstance(value, list):
        return (',' if ',' in like else '|').join(map(_words, value))           # (each setting has its own sign between two)
    return str(value).lower() if isinstance(value, bool) else str(value)


def as_it_was(tries=10):
    """Kodi 22 writes the settings of a folder anew as soon as it opens there, as version 4 of its file, and Kodi 21 refuses such a file as a
    whole and begins with its own (SettingsManager.cpp; seen in the lab and on GitHub's Windows, 1 Jan 2027). Nothing in it that Kodi 21 had
    was changed, apart from a disc drive's and a volume's, so it becomes version 2 again.
    And beside what equals the app's own stands "default", and Kodi goes by that word and not by the value. The app's own are the build's
    choices (Hebrew, the skin, the subtitles). What the Wizard last noted of them in Kodi 21 is written there again (inside_app.remember());
    where it noted nothing they stay, in the folder of the build and where the add-on they name lives in that folder. The rest goes back to
    Kodi 21's own, as it was. Returns how many choices there were."""
    master, count = xbmcvfs.translatePath('special://masterprofile/'), 0
    build, addons = os.path.isfile(os.path.join(master, 'kodipovil.provisioned')), xbmcvfs.translatePath('special://home/addons/')
    with zipfile.ZipFile(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'bootstrap', 'config.zip')) as pack:
        chosen = dict(re.findall(r'<setting id="([^"]+)"(?: /)?>([^<]*)', pack.read('guisettings.xml').decode('utf-8')))
    for folder in sorted({os.path.normpath(master), os.path.normpath(xbmcvfs.translatePath('special://profile/'))}):
        path, had = os.path.join(folder, 'guisettings.xml'), {}
        try:
            with open(os.path.join(folder, 'addon_data', 'plugin.program.kodipovilwizard', 'kodi21_settings.json'), encoding='utf-8') as noted:
                had = json.load(noted)
        except (OSError, ValueError):
            pass
        for _ in range(tries):
            with open(path, encoding='utf-8', newline='') as source:
                text = source.read()
            if text.rstrip().endswith('</settings>'):
                break
            xbmc.sleep(200)             # (Kodi is just writing it)
        else:
            continue

        def choice(found):
            ident, stands = found.group(1), found.group(2) or ''
            if ident in had:
                stands = escape(_words(had[ident], chosen.get(ident, '')))
            elif had or ident not in chosen or not (build or stands and os.path.isdir(os.path.join(addons, stands))):       # (what it could not note had no meaning there)
                return found.group(0)
            return '<setting id="%s">%s</setting>' % (ident, stands)
        new = _AT_DEFAULT.sub(choice, re.sub(r'<settings version="\d+"', '<settings version="2"', text, count=1))
        if new != text:
            with open(path + '.povil-tmp', 'w', encoding='utf-8', newline='') as out:
                out.write(new)
            os.replace(path + '.povil-tmp', path)
            count += text.count(' default="true"') - new.count(' default="true"')
    say('the settings of the Kodi that lives here are its own again, %d of them choices of the build' % count)
    return count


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
