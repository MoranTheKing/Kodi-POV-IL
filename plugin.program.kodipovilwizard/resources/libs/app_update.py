# -*- coding: utf-8 -*-
"""The next number of the Kodi 22 app itself.

What is in the build comes in by itself while Kodi goes on running (live_update.py). A new Kodi is another thing: that is the application, and
only the system can put one in the place of another. So this looks at the list that every number of the app brings (app.json, made by
tools/kodi22/app_list.py, beside the three files whose addresses never change), and when this device has an older Kodi than the list's it asks once,
brings the file, checks it and hands it over: Android asks whether to install it, the installer for Windows does the rest by itself. A number that
only carries newer add-ons is no reason to ask anybody: whoever has the app has those already ("since" in the list).

The build of Kodi 21 on Windows gets the app the same way (moving_talk.new_app). On Android an application that installs another needs a right
that Kodi 21 does not have: there the address goes to a browser."""
import hashlib
import json
import os
import re
import shutil
import struct
import time
import urllib.request

import xbmc
import xbmcgui
import xbmcvfs

from resources.libs.common import logging
from resources.libs.common.config import CONFIG
from resources.libs.patches import povil_place

PLACE = 'https://github.com/MoranTheKing/Kodi-POV-IL/releases/download/app22/'
LIST, FILE = 'app.json', 'Kodi-POV-IL-22-'
ROOM = 'special://temp/povil-app/'      # (in Kodi's own temporary folder: no backup takes it along)
HEADING = 'גרסה חדשה של האפליקציה'
ASK = '%s[CR]ההורדה היא %d מגה, והחשבונות, המועדפים וההיסטוריה נשארים.[CR]%s'
ASK_ANDROID, ASK_WINDOWS = 'להתקין עכשיו?', 'קודי ייסגר, הגרסה החדשה תותקן ותיפתח לבד. להתקין עכשיו?'
LINE = 'יצאה גרסה חדשה, עם קודי מעודכן.'
YES, LATER = 'להתקין', 'לא עכשיו'
COMES, STOP = 'מורידים את הגרסה החדשה…', 'להפסיק את ההורדה?'
READY = 'ההורדה הסתיימה. עכשיו אנדרואיד ישאל אם לעדכן.[CR]נפתח מסך הגדרות? מאשרים בו את ההתקנה וחוזרים אחורה.[CR]בסוף לוחצים על ״פתיחה״.'
FAILED = 'ההורדה לא הצליחה, ושום דבר לא השתנה. אפשר לנסות שוב מאוחר יותר.'
FULL = 'אין מספיק מקום פנוי במכשיר. צריך לפנות עוד בערך %d מגה, ואז לנסות שוב.'
BY_HAND = 'לא הצלחנו לפתוח כאן את ההתקנה. אפשר להוריד את הגרסה החדשה מהאתר:[CR][B]morantheking.github.io/Kodi-POV-IL/22[/B]'
# Who installs applications on this Android: Google's, Android's own, and the makers' that have one of theirs
INSTALLERS = ('com.google.android.packageinstaller', 'com.android.packageinstaller', 'com.miui.packageinstaller', 'com.samsung.android.packageinstaller')
FLAGS = 0x10000000 | 1      # a task of its own, and it may read this one file
AGAIN = 3 * 24 * 3600       # "not now" is an answer for a few days,
BROKEN = 24 * 3600          # and what did not work is not offered again the same day
STALLS = 4                  # seconds without a byte: the line is asked anew, and whoever stops it does not wait
MOST = 400 * 1024 * 1024
TIMES = 3                   # the file, its copy in the system, and what Kodi lays out of it


class Stopped(Exception):
    """Whoever wanted it has changed their mind."""


class NoRoom(Exception):
    """args[0]: how many bytes are missing"""


def say(text, level=xbmc.LOGINFO):
    logging.log('[AppUpdate] ' + text, level=level)


def android():
    return bool(xbmc.getCondVisibility('System.Platform.Android'))


def kind():
    """Which of the three files is this device's, '' where there is none for it."""
    if android():
        return '%dbit.apk' % (struct.calcsize('P') * 8)
    return 'Setup.exe' if xbmc.getCondVisibility('System.Platform.Windows') else ''


def fits():
    """Windows: does the installer take this computer (windows.nsi: 64 bits, Windows 10)?
    (Inside Kodi `major` says 6.2 on every Windows from 8 on, seen with Windows 11 in Kodi 21 and 22; the true number is `platform_version`.)"""
    import sys
    bits = os.environ.get('PROCESSOR_ARCHITEW6432') or os.environ.get('PROCESSOR_ARCHITECTURE') or ''
    return bits.upper() in ('AMD64', 'ARM64') and sys.getwindowsversion().platform_version[0] >= 10


def of_the_store():
    """A Kodi from Microsoft's store: what it starts lives in its own closed box, and a build installed from there would be lost to the rest of Windows."""
    return '\\windowsapps\\' in xbmcvfs.translatePath('special://xbmc/').lower().replace('/', '\\')


def number():
    """The number of the app that runs, 0 where the build is not inside."""
    found = re.search(r'povil\.(\d+)$', str(povil_place.bundle().get('build') or ''))
    return int(found.group(1)) if found else 0


def _open(address, begin=0):
    request = urllib.request.Request(address, headers={'User-Agent': getattr(CONFIG, 'USER_AGENT', 'Kodi POV IL')})
    if begin:
        request.add_header('Range', 'bytes=%d-' % begin)
    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=20)


def read():
    """What the list says for this device: {'number', 'since', 'line', 'size', 'sha256'}, None when there is no answer (or no file for it)."""
    try:
        with _open(PLACE + LIST) as answer:
            listed = json.loads(answer.read(64 * 1024).decode('utf-8'))
        mine = listed['files'][kind()]
        found = {'number': int(listed['number']), 'since': int(listed['since']), 'size': int(mine['size']), 'sha256': str(mine['sha256']).lower(),
                 'line': re.sub(r'\s+', ' ', re.sub(r'\[[^\]]*\]', '', str(listed.get('line') or ''))).strip()[:160] or LINE}
    except Exception as error:
        say('the list: %s: %s' % (type(error).__name__, error), xbmc.LOGWARNING)
        return None
    if not (0 < found['since'] <= found['number'] and 0 < found['size'] <= MOST and re.match(r'[0-9a-f]{64}$', found['sha256'])):
        say('the list makes no sense', xbmc.LOGWARNING)
        return None
    return found


# ---------------------------------------------------------------- the file
def _sum(path):
    whole = hashlib.sha256()
    with open(path, 'rb') as source:
        for piece in iter(lambda: source.read(1024 * 1024), b''):
            whole.update(piece)
    return whole.hexdigest()


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _impatient(answer):
    """The first byte may take its time, and a line that stands still in the middle may not: a read that waits hears neither "stop" nor Kodi closing."""
    try:
        answer.fp.raw._sock.settimeout(STALLS)
    except AttributeError:
        pass


def fetch(listed, step=lambda done, of: None, monitor=None):
    """The file, whole and checked: its path. It goes on where it was cut, on a line that loses bytes too; step() may end it."""
    monitor, folder = monitor or xbmc.Monitor(), xbmcvfs.translatePath(ROOM)
    path, size = os.path.join(folder, FILE + kind()), listed['size']
    part = path + '.%d.part' % listed['number']
    if _size(path) == size and _sum(path) == listed['sha256']:
        return path
    os.makedirs(folder, exist_ok=True)
    for name in os.listdir(folder):             # (of another number)
        if os.path.join(folder, name) != part:
            os.remove(os.path.join(folder, name))
    try:
        missing = TIMES * size - _size(part) - shutil.disk_usage(folder).free
    except OSError:
        missing = 0
    if missing > 0:
        raise NoRoom(missing)
    idle = 0
    while _size(part) != size:
        before = _size(part)
        if before > size:
            os.remove(part)
            before = 0
        try:
            with _open(PLACE + FILE + kind(), before) as answer:
                _impatient(answer)
                goes_on = before and answer.status == 206
                with open(part, 'ab' if goes_on else 'wb') as out:
                    done = before if goes_on else 0
                    while done < size:
                        if monitor.abortRequested():
                            raise Stopped()
                        piece = answer.read1(min(64 * 1024, size - done))      # (what is here already: nothing is lost with a line that breaks)
                        if not piece:
                            break
                        out.write(piece)
                        done += len(piece)
                        step(done, size)
        except OSError as error:                # (whatever urllib has to tell is one)
            if getattr(error, 'errno', None) == 28:
                raise NoRoom(size)
            say('%d of %d bytes: %s: %s' % (_size(part), size, type(error).__name__, error), xbmc.LOGWARNING)
        idle = 0 if _size(part) > before else idle + 1
        if idle > 4:
            raise IOError('no more of it comes')
        step(_size(part), size)                 # (whoever has pressed "stop" meanwhile is heard here)
        if _size(part) != size and monitor.waitForAbort(1 + 2 * idle):
            raise Stopped()
    if _sum(part) != listed['sha256']:
        os.remove(part)
        raise IOError('it is not the file of the list')
    os.replace(part, path)
    return path


# ---------------------------------------------------------------- into its place
def _to_android(path, monitor):
    """Kodi 22 hands a file under /storage/ to another application (XBMCApp.cpp, StartActivity)."""
    from resources.libs import moving_talk
    for who in INSTALLERS:
        xbmc.executebuiltin('StartAndroidActivity("%s","android.intent.action.VIEW","application/vnd.android.package-archive","%s","%d")' % (who, path, FLAGS))
        for _ in range(8):
            if monitor.waitForAbort(.5) or not moving_talk._in_front():
                return True
    return False


def _to_windows(path):
    """The installer waits until this Kodi is closed, and opens the new one. Out of the build of Kodi 21 it hears where that build stands:
    a computer may have two, and the one that was looked at first had nobody's accounts in it (a viewer, 1 Jan 2027)."""
    import subprocess
    from resources.libs import own_folder
    from resources.libs.patches import povil_place
    old = '' if povil_place.inside() else ' /OLD="%s"' % xbmcvfs.translatePath('special://home/').rstrip('\\/')
    subprocess.Popen('"%s"%s' % (path, old), cwd=os.environ.get('SystemRoot') or None, env=own_folder.surroundings(), close_fds=True,
                     creationflags=0x00000008 | 0x00000200)          # (on its own)


def bring(listed, monitor=None, heading=HEADING):
    """Whoever sits there has said yes. True: the system has it in its hands now (on Windows this Kodi closes). False: they do not want it any
    more. None: it did not work."""
    from resources.libs import moving_talk
    monitor = monitor or xbmc.Monitor()
    window = moving_talk._Progress(heading, COMES, STOP)
    try:
        path = fetch(listed, window, monitor)
    except (Stopped, moving_talk.moving.Stopped, moving_talk._KodiCloses):
        window.close()
        return False
    except Exception as error:
        window.close()
        say('%s: %s' % (type(error).__name__, error), xbmc.LOGERROR)
        xbmcgui.Dialog().ok(heading, FULL % (error.args[0] // 1000000 + 1) if isinstance(error, NoRoom) else FAILED)
        return None
    window.close()
    say('number %d is here and whole' % listed['number'])
    if not android():
        try:
            _to_windows(path)
        except OSError as error:            # (a computer that lets nobody start it)
            say('%s: %s' % (type(error).__name__, error), xbmc.LOGERROR)
            xbmcgui.Dialog().ok(heading, BY_HAND)
            return None
        xbmc.executebuiltin('Quit')
        return True
    xbmcgui.Dialog().ok(heading, READY)
    if _to_android(path, monitor):
        return True
    xbmcgui.Dialog().ok(heading, BY_HAND)
    return None


# ---------------------------------------------------------------- in the app: whether to ask
def _memory():
    return os.path.join(xbmcvfs.translatePath('special://masterprofile/addon_data/'), CONFIG.ADDON_ID, 'app_update.json')


def _said_later(listed):
    try:
        with open(_memory(), encoding='utf-8') as source:
            was = json.load(source)
        return was['since'] == listed['since'] and 0 <= time.time() - was['time'] < (BROKEN if was.get('broken') else AGAIN)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _remember(listed, broken=False):
    os.makedirs(os.path.dirname(_memory()), exist_ok=True)
    with open(_memory(), 'w', encoding='utf-8') as out:
        json.dump({'since': listed['since'], 'time': int(time.time()), 'broken': broken}, out)


def tidy():
    """The file has done its work, or nobody wanted it in the end."""
    folder = xbmcvfs.translatePath(ROOM)
    if os.path.isdir(folder):
        shutil.rmtree(folder, ignore_errors=True)


def offer(monitor, asked, quiet):
    """From the live update's thread, when the rest of the build is the newest. asked: somebody has pressed "check for updates" (monitor.asked:
    or does so now). quiet(asked): would a question bother nobody now?"""
    from resources.libs.patches import profile_age_guard
    here = number()
    if not here or not kind() or profile_age_guard.active_policy() is not None:
        return False
    listed = read()
    if not listed:
        return False
    if here >= listed['since']:
        tidy()
        return False
    say('number %d is here, and Kodi is a newer one since %d' % (here, listed['since']))
    if _said_later(listed) and not asked:
        return False
    while not quiet(asked or monitor.asked):
        if monitor.waitForAbort(1):
            return False
    from resources.libs import moving_talk
    monitor.asked = False               # (this is the answer to whoever has pressed it meanwhile)
    answer = moving_talk._question(HEADING, ASK % (listed['line'], listed['size'] // 1000000 + 1, ASK_ANDROID if android() else ASK_WINDOWS), LATER, YES)
    if answer is None:                  # (nobody has answered: the window was closed for them)
        return False
    done = bring(listed, monitor) if answer else False
    _remember(listed, broken=done is None)
    return bool(done)
