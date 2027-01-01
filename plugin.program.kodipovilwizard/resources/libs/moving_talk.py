# -*- coding: utf-8 -*-
"""The move from the build of Kodi 21 to the Kodi 22 app beside it, as the viewer meets it (moving.py does the work). Told here for
Android. On Windows the installer asks, and the app does when that brought no accounts: it copies as up to Android 10 (moving_pc.py).

In the app: once, at the first quiet moment of the home, it asks. Up to Android 10 it copies by itself; since Android 11 it
leaves a note and opens the old build. In the old build this same module sees the note, asks, packs and opens the app again.
Then Kodi 22 closes, the copy takes its place, and Kodi opens by itself: no code to type, and nothing to start by hand."""
import json
import os
import re
import shutil
import signal
import struct
import threading
import time

import xbmc
import xbmcgui
import xbmcvfs

from resources.libs import moving, moving_pc
from resources.libs.common import logging
from resources.libs.common.config import CONFIG
from resources.libs.patches import povil_place

HEADING, HEADING_THERE = 'הבילד הקודם', 'האפליקציה החדשה'
WHAT = 'את החשבונות, המועדפים, היסטוריית הצפייה והקיצורים'
FOUND = 'מצאנו במכשיר את הבילד הקודם. להעביר לכאן ' + WHAT + '?'
FOUND_PC = 'מצאנו במחשב בילד קודם, שהיה פתוח לאחרונה ב־%s. להעביר לכאן ' + WHAT + '?'
WAITS_PC = 'החשבונות שלכם עוד לא מחוברים כאן, אבל בבילד הקודם שבמחשב הם מחוברים. להעביר לכאן ' + WHAT + '?'
MAYBE = 'אם הבילד מותקן גם בקודי הרגיל שבמכשיר, אפשר להעביר לכאן ' + WHAT + '. להעביר?'
AS_IT_WAS = 'הבילד הקודם נשאר בדיוק כמו שהוא.'
INSTEAD = 'מה שהוגדר כאן בינתיים יוחלף.'
THERE = 'הוא ייפתח לרגע וישאל אם להעביר. בוחרים שם ״להעביר״, והאפליקציה הזאת חוזרת לבד.'
WAITS = 'מחכים לתשובה מהבילד הקודם…[CR]אם הוא נפתח ולא שאל כלום, תנו לו דקה או שתיים: אולי הוא מתעדכן.'
STILL = 'הבילד הקודם עוד לא ענה. אם הוא התעדכן ונסגר, פשוט פותחים אותו שוב. לפתוח?'
COMES = 'מעבירים לכאן את הדברים שלכם…'
AGAIN = 'הכול כאן. קודי נסגר עכשיו ונפתח לבד…'
HERE = 'הכול עבר: החשבונות, המועדפים וההיסטוריה'
ASKED = 'האפליקציה החדשה עם קודי 22 מבקשת להעתיק אליה ' + WHAT + '.[CR]כאן שום דבר לא משתנה. אם לא ביקשתם את זה עכשיו, עונים לא.'
PACKS = 'אוספים את הדברים שלכם…'
FULL = 'אין מספיק מקום פנוי במכשיר. צריך לפנות עוד בערך %d מגה, ואז לנסות שוב.'
FAILED = 'ההעברה לא הצליחה, ושום דבר לא השתנה. אפשר לנסות שוב מהתפריט של האשף.'
REFUSED = 'שום דבר לא הועבר. אפשר לנסות שוב מהתפריט של האשף.'
ANY_TIME = 'אפשר להעביר מתי שרוצים, מהתפריט של האשף'
STOP = 'להפסיק את ההעברה?'
NOBODY = 'לא מצאנו במכשיר את הבילד הקודם.'
NOBODY_PC = 'לא מצאנו במחשב בילד קודם.'
YES, NO, LATER, OPEN, GO_ON, END = 'להעביר', 'לא', 'לא עכשיו', 'לפתוח', 'להמשיך', 'להפסיק'
NEW_BUILD, GET = 'הבילד עם קודי 22', 'להוריד'
NOTE = 806          # the number of the news that tell about it
PAGE = 'morantheking.github.io/Kodi-POV-IL/22'
APK = 'https://github.com/MoranTheKing/Kodi-POV-IL/releases/download/app22/Kodi-POV-IL-22-%dbit.apk'
BESIDE = 'האפליקציה החדשה מותקנת ליד הבילד הזה ולא במקומו, וכאן שום דבר לא משתנה.[CR]כשפותחים אותה היא שואלת אם להעביר אליה ' + WHAT + '.[CR]להוריד אותה עכשיו?'
BESIDE_PC = 'הבילד עם קודי 22 מותקן ליד הבילד הזה ולא במקומו, ושואל אם להביא אליו מכאן את החשבונות, המועדפים וההגדרות.[CR]%s'
BRING_PC, PAGE_PC = 'קודי ייסגר, והבילד החדש ייפתח לבד. להוריד ולהתקין עכשיו?', 'לפתוח את דף ההורדה?'
ALREADY = 'האפליקציה החדשה כבר מותקנת כאן. לפתוח אותה?'
ALREADY_PC = 'הבילד עם קודי 22 כבר מותקן במחשב. סוגרים את קודי, ופותחים את ״Kodi POV IL 22״ משולחן העבודה.'
BY_HAND = 'לא נפתח כאן דפדפן. פותחים את האפליקציה Downloader ומקלידים בה:[CR][B]' + PAGE + '[/B][CR]ומשם מורידים את הקובץ לאנדרואיד.'
TOO_OLD_PC = 'הבילד עם קודי 22 צריך Windows 10 ומעלה, 64 ביט. הבילד הזה ממשיך להתעדכן כרגיל.'
TOO_OLD = 'האפליקציה החדשה צריכה אנדרואיד 7 ומעלה, וכאן יש גרסה ישנה יותר. הבילד הזה ממשיך להתעדכן כרגיל.'
QUIET = 'Window.IsActive(home) + !System.HasActiveModalDialog'
# Windows asks at any start, also of somebody who is choosing a film right now, and the first button says yes: not under a key that is being pressed
STILL_PC = QUIET + ' + System.IdleTime(3)'
# The old build may be left anywhere (in this menu, whose line brought the app), and somebody waits: everywhere but in a film, in what comes
# before the home, and in the window in which a profile is being made (build_profiles.py works there, and a child's gets its mark a moment later)
ANYWHERE = '!System.HasActiveModalDialog + !' + ' + !'.join('Window.IsActive(%s)' % name for name in (
    'startup', 'loginscreen', 'profiles', 'fullscreenvideo', 'visualisation'))
NOTHING_OPEN = (0, 9999, 10000)
GALLERY = 11166                 # Onyx's clock, for somebody who is not there
OFTEN = 3                       # a window that closed without an answer comes again, but not for ever


def say(text, level=xbmc.LOGINFO):
    logging.log('[Moving] ' + text, level=level)


def _places():
    """(this Kodi's folder, the device's shared folder)"""
    home = os.path.normpath(xbmcvfs.translatePath('special://home/'))
    return home, home.split('/Android/data/')[0] if '/Android/data/' in home else '/storage/emulated/0'


def _music():
    return os.path.join(_places()[1], 'Music')


def _parts():
    from resources.libs.live_update import PARTS
    return [listed + others for listed, others in PARTS.values()]


def _carried():
    """What does not have to come along: the add-ons that stand in the app itself, Kodi's and the build's, and what left the build.
    Kodi has an Estuary of its own, and that is not the build's: whoever uses the build's brings it along."""
    from resources.libs.live_update import ESTUARY
    from resources.libs.skin_retirement import RETIRED
    try:
        own = os.listdir(xbmcvfs.translatePath('special://xbmc/addons/'))
    except OSError:
        own = []
    return set(own) - {ESTUARY} | set(povil_place.bundle().get('addons', {})) | set(RETIRED)


def _answer_path():
    return os.path.join(CONFIG.USERDATA, 'addon_data', CONFIG.ADDON_ID, 'moved.json')


def _write_answer(path, answer, **more):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as out:
        json.dump(dict(more, answer=answer, time=int(time.time())), out)


def find():
    """The build of Kodi 21 on this device: ('folder', its Kodi's folder) where it may be read, ('app', its name) where it has
    to be asked, None when there is none. On Windows, whose installer has asked already: only one whose accounts are missed here."""
    if moving_pc.here():
        missed = moving_pc.waits_there()
        return missed and ('folder', missed[1])
    _, storage = _places()
    try:
        os.listdir(os.path.join(storage, 'Android', 'data'))        # (since Android 11 nobody may)
        for name in moving.OLD_APPS:
            home = os.path.join(storage, 'Android', 'data', name, 'files', '.kodi')
            if moving.is_build(home):
                return 'folder', home
        return None
    except OSError:
        pass
    try:
        apps = xbmcvfs.listdir('androidapp://sources/apps/')[1]
    except Exception:
        return None
    return next((('app', name) for name in moving.OLD_APPS if name in apps), None)


def _at_rest(monitor, seconds, still=lambda: True, where=QUIET):
    """Waits until the home stands there and nothing over it. False when that did not come."""
    end, quiet = time.monotonic() + seconds, 0
    while time.monotonic() < end and still():
        quiet = quiet + 1 if xbmc.getCondVisibility(where) and xbmcgui.getCurrentWindowDialogId() in NOTHING_OPEN \
            and xbmcgui.getCurrentWindowId() != 9999 else 0             # (9999: none at all, while a skin or a profile is loaded)
        if quiet > 2:
            return True
        if monitor.waitForAbort(.3):
            return False
    return False


def _in_front():
    """Is this app the one on the screen? Android gives the one in front the best place in its list."""
    try:
        with open('/proc/self/oom_score_adj', encoding='ascii') as source:
            return int(source.read()) < 100
    except (OSError, ValueError):
        return True


def _question(heading, text, no, yes, first_yes=True):
    """True, False, or None when nobody answered: Kodi closes every window when the skin is loaded anew (the first start after
    an update does that), and that looks the same as a no. A real one comes with a key."""
    answer = xbmcgui.Dialog().yesno(heading, text, no, yes, defaultbutton=xbmcgui.DLG_YESNO_YES_BTN if first_yes else xbmcgui.DLG_YESNO_NO_BTN)
    return True if answer else False if xbmc.getGlobalIdleTime() < 2 else None


class _KodiCloses(Exception):
    """In the middle of it. Nobody has said stop, so the next start goes on from where this is."""


class _Progress:
    def __init__(self, heading, text, stop=STOP):
        self.heading, self.said, self.stop, self.last, self.monitor = heading, text, stop, -1, xbmc.Monitor()
        self._open(0)

    def _open(self, percent):
        self.box = xbmcgui.DialogProgress()
        self.box.create(self.heading, self.said)
        self.box.update(percent)

    def stopped(self):
        """Cancel is the only button here, so a second OK presses it: ask."""
        if self.monitor.abortRequested():
            raise _KodiCloses()
        if self.box.iscanceled():
            self.box.close()
            if _question(self.heading, self.stop, GO_ON, END, first_yes=False):
                raise moving.Stopped()
            self._open(max(0, self.last))

    def __call__(self, done, total):
        percent = min(100, int(100 * done / (total or 1)))
        if percent != self.last:
            self.last = percent
            self.box.update(percent)
        self.stopped()

    def text(self, text, percent=0):
        self.said, self.last = text, percent
        self.box.update(percent, text)

    def close(self):
        self.box.close()


def _told(error, heading=HEADING):
    """What the viewer hears when it did not work."""
    if isinstance(error, moving.Stopped):
        return say('stopped by the viewer')
    if isinstance(error, _Refused):
        return xbmcgui.Dialog().ok(heading, REFUSED)
    say('%s: %s' % (type(error).__name__, error), xbmc.LOGERROR)
    full = isinstance(error, moving.NoRoom) or getattr(error, 'errno', None) == 28
    xbmcgui.Dialog().ok(heading, FULL % max(50, (error.args[0] if isinstance(error, moving.NoRoom) else 0) // 1000000 + 1) if full else FAILED)


# ---------------------------------------------------------------- in the app
def move(found, monitor=None):
    """The viewer wants it. Returns only when it did not come to its end: at the end this Kodi closes."""
    monitor, home = monitor or xbmc.Monitor(), _places()[0]
    (kind, where), ident = found, None
    xbmc.executebuiltin('PlayerControl(Stop)')
    window = _Progress(HEADING, COMES if kind == 'folder' else WAITS)
    try:
        moving.forget(home)
        if kind == 'folder':
            made = moving.copy(where, home, _carried(), _parts(), window)
        else:
            ident, mine = moving.ask(_music(), _carried())
            moving.keep_state(home, step='waiting', id=ident, mine='%x' % mine, source=where, time=time.time())
            say('note %s for %s' % (ident, where))
            xbmc.executebuiltin('StartAndroidActivity(%s)' % where)
            if not _wait(ident, where, window, monitor):
                return False
            made = _open_pack(home, ident, mine, window)
        _finish(home, where, made, window, monitor, ident)
    except _KodiCloses:
        say('Kodi closes: the next start goes on')
    except Exception as error:
        _drop_note(home)
        window.close()
        _told(error)
    finally:
        window.close()
    return False


class _Refused(Exception):
    """Somebody said no there."""


def _open_again(where, window, monitor):
    window.close()
    for _ in range(OFTEN):
        answer = _question(HEADING, STILL, LATER, OPEN)
        if answer is not None:
            break
        if monitor.waitForAbort(2):
            raise _KodiCloses()
    if not answer:
        raise moving.Stopped()
    window._open(0)
    xbmc.executebuiltin('StartAndroidActivity(%s)' % where)


def _wait(ident, where, window, monitor):
    """Until the old build has answered. Whoever comes back here without an answer can open it again: a build that was not up
    to date brings its update first, and closes."""
    away, back, tries = False, 0, 0
    while not moving.answered(_music(), ident):
        window.stopped()
        front, tries = _in_front(), tries + 1
        away, back = away or not front or tries > 20, back + 1 if front and away else 0
        if back > 4:
            _open_again(where, window, monitor)
            away, back, tries = False, 0, 0
        if monitor.waitForAbort(1):
            return False
    if moving.answered(_music(), ident)[1].get('no'):
        raise _Refused()
    return True


def _open_pack(home, ident, mine, window):
    window.text(COMES)
    return moving.unpack(home, _music(), ident, mine, window)


def _take_away(ident):
    """The note and the package leave the Music folder. (Where the app may not remove the package, the old build does it when the note is gone.)"""
    for path in (moving.note_path(_music(), ident), moving.pack_path(_music(), ident)) if ident else ():
        try:
            os.remove(path)
        except OSError:
            pass


def _drop_note(home):
    _take_away(moving.state(home).get('id'))
    moving.forget(home)


def _finish(home, where, made, window, monitor, ident=None):
    if not moving.ready(home):
        raise ValueError('nothing came')
    from resources.libs import inside_app, old_cache
    inside_app.settle_kept(os.path.join(moving.staging(home), 'userdata'))      # (Kodi reads its shortcuts once, when it starts)
    try:
        old_cache.rest_there(moving.staging(home))
    except Exception as error:      # (a message at the start is no reason to lose everything that came)
        say('%s keeps its own start: %s' % (old_cache.IDENT, type(error).__name__))
    _write_answer(os.path.join(moving.staging(home), 'userdata', 'addon_data', CONFIG.ADDON_ID, 'moved.json'), 'yes', source=where, made=made)
    moving.keep_state(home, step='ready', source=where, made=made, id=ident, time=time.time())
    _take_away(ident)           # (not before: ended up to here, the next start opens the package once more)
    say('everything is here from %s; made for Kodi 21 alone: %s' % (where, made))
    window.text(AGAIN, 100)
    if not moving_pc.here():
        os.sync()               # (all of it is on the disk before it gets its names)
    _leave(home, window, monitor)


def _leave(home, window, monitor):
    for _ in range(600):        # (Android lets an app open something only while it is on the screen)
        if _in_front():
            break
        if monitor.waitForAbort(.5):
            return
    monitor.waitForAbort(2)
    window.close()
    _again(home)


def _written(log, start, end):
    """Kodi writes its settings and the skin's a last time when it closes. The line after that in its log says that it has."""
    while time.monotonic() < end:
        try:
            with open(log, 'rb') as source:
                source.seek(start)
                if b'Stopping all' in source.read():
                    return True
        except OSError:
            pass
        time.sleep(.05)
    return False


def _again(home):
    """Kodi closes, the copy takes its place, and Kodi 22 opens by itself: whoever starts it while it closes is let in as soon as
    it has ended (its RestartActivity). A script hears that from Kodi. In a service the monitors know it by themselves, earlier,
    and Kodi's word does not come through any more (home_first.py)."""
    had = moving.state(home)
    tries = int(had.get('tries') or 0) + 1
    moving.keep_state(home, **dict(had, tries=tries))
    if moving_pc.here():
        try:
            moving_pc.exchange(home)
        except OSError as error:        # (nothing has changed: Kodi stays open, and the viewer hears it)
            _drop_note(home)
            return _told(error)
        return xbmc.executebuiltin('Quit')
    heard, log = threading.Event(), xbmcvfs.translatePath('special://logpath/kodi.log')

    class Ear(xbmc.Monitor):
        def onNotification(self, sender, method, data):
            if method == 'System.OnQuit':
                heard.set()
    ear, start, end = Ear(), os.path.getsize(log) if os.path.exists(log) else 0, time.monotonic() + 40
    xbmc.executebuiltin('Quit')
    xbmc.executebuiltin('StartAndroidActivity(%s)' % moving.NEW_APP)
    while not ear.waitForAbort(.05) and not heard.is_set():
        if time.monotonic() > end:
            say('Kodi did not close', xbmc.LOGWARNING)
            return False
    # Its scripts have five seconds from that word on; the earlier knowledge may come long before Kodi writes
    sure = heard.is_set() or tries > 1
    if not _written(log, start, time.monotonic() + (3.5 if sure else 20)):
        say('Kodi did not say that it has written its settings', xbmc.LOGWARNING)
        if not sure:            # (perhaps only this service has to stop: the next start does it)
            return False
    try:
        moving.lay_in(home)     # (from here to the end there is nothing between: Kodi writes nothing over it any more)
    except OSError as error:    # (what stood there stands there again, and the next start tries once more)
        say('the copy did not take its place: %s' % error, xbmc.LOGERROR)
    os.kill(os.getpid(), signal.SIGKILL)


def _settle(home, monitor):
    """The first start with everything here."""
    had = moving.state(home)
    if not _at_rest(monitor, 600):
        return
    xbmcgui.Dialog().notification(CONFIG.ADDONTITLE, HERE, CONFIG.ADDON_ICON, 6000, False)
    if monitor.waitForAbort(60):
        return                  # (what was here before leaves only after a good minute)
    _take_away(had.get('id'))
    say('what stood here before leaves: %s' % moving.forget(home, everything=True))
    # The parts of Kodi that are made anew for each Kodi: the television client with the viewer's channels, for example
    for ident in had.get('made') or ():
        if ident.startswith('pvr.') and not xbmc.getCondVisibility('System.HasAddon(%s)' % ident) and _at_rest(monitor, 3600):
            say('%s is offered again' % ident)
            xbmc.executebuiltin('InstallAddon(%s)' % ident)


def _asks(whether):
    """Onyx's welcome waits for this word: 1 there is something to ask first, 0 there is nothing."""
    xbmcgui.Window(10000).setProperty('povil.asks', '1' if whether else '0')


def _new_side(monitor, settled=lambda: True):
    home, _ = _places()
    had = moving.state(home)
    step = had.get('step')
    if step == 'ready' and not moving.ready(home):
        _asks(False)
        return _settle(home, monitor)
    waits = step == 'waiting' and time.time() - float(had.get('time') or 0) < moving.FRESH
    if step != 'ready' and not waits:           # (a note that nobody answered, a copy that was cut)
        _drop_note(home)
    found = None if step == 'ready' or waits or os.path.isfile(_answer_path()) else find()
    _asks(step == 'ready' or waits or found)
    try:
        while not settled():                        # (the app's own first start lays its files right now)
            if monitor.waitForAbort(.5):
                return
        for _ in range(OFTEN):
            if not (step == 'ready' or waits or found) or not _at_rest(monitor, 900, where=STILL_PC if moving_pc.here() else QUIET):
                return
            if step == 'ready':                     # (cut before it took its place)
                if int(had.get('tries') or 0) > 2:  # (never a device that closes at every start)
                    _drop_note(home)
                    return _told(ValueError('it did not take its place'))
                return _leave(home, _Progress(HEADING, AGAIN), monitor)
            if waits:
                return _late_answer(home, had, monitor)
            if _offer(found, monitor) is not None:
                return
    finally:
        _asks(False)


def _late_answer(home, had, monitor):
    """The app was ended while the old build was on the screen (a small device has no room for both): its answer may be here."""
    ident, where = str(had.get('id')), str(had.get('source'))
    window = _Progress(HEADING, WAITS)
    try:
        if not moving.answered(_music(), ident) and not monitor.waitForAbort(3) and not moving.answered(_music(), ident):
            _open_again(where, window, monitor)
        if _wait(ident, where, window, monitor):
            _finish(home, where, _open_pack(home, ident, int(had['mine'], 16), window), window, monitor, ident)
    except _KodiCloses:
        say('Kodi closes: the next start goes on')
    except Exception as error:
        _drop_note(home)
        window.close()
        _told(error)
    finally:
        window.close()


def _offer(found, monitor, closed=None, others=False):
    """None when nobody answered. Windows: closed: when that build was open last, others: there is an older one to ask about."""
    kind, where = found
    lines = [FOUND if where != 'org.xbmc.kodi' else MAYBE, THERE if kind == 'app' else AS_IT_WAS]
    if moving_pc.here():
        lines[0] = FOUND_PC % moving_pc.day(closed) if closed else WAITS_PC
    begun = os.path.join(CONFIG.USERDATA, 'kodipovil.inside')
    if closed or os.path.isfile(begun) and time.time() - os.path.getmtime(begun) > 1800:
        lines.append(INSTEAD)
    say('found: %s %s' % found)
    answer = _question(HEADING, '[CR]'.join(lines), LATER, YES)
    if answer:
        move(found, monitor)
    if answer is False and not others:
        _write_answer(_answer_path(), 'no')
        xbmcgui.Dialog().notification(CONFIG.ADDONTITLE, ANY_TIME, CONFIG.ADDON_ICON, 5000, False)
    return answer


def by_hand():
    """The line in the Wizard's menu."""
    if moving_pc.here():
        builds = moving_pc.builds()
        for closed, home in builds:             # (the one that was open last first, and after a "no" the one before it)
            if _offer(('folder', home), xbmc.Monitor(), closed, home != builds[-1][1]) is not False:
                break
        return None if builds else xbmcgui.Dialog().ok(HEADING, NOBODY_PC)
    found = find()
    if found:
        _offer(found, xbmc.Monitor())
    else:
        xbmcgui.Dialog().ok(HEADING, NOBODY)


# ---------------------------------------------------------------- in the build of Kodi 21
def new_app(monitor=None):
    """The line in the old build's menu that brings the app. Kodi 21 has no right to install an app: the address goes to whatever
    opens addresses on this device (a browser, or Downloader), and what comes from there Android installs."""
    if not xbmc.getCondVisibility('System.Platform.Android'):
        return _new_app_pc(monitor)
    if _new_app_here():
        if xbmcgui.Dialog().yesno(NEW_BUILD, ALREADY, LATER, OPEN):
            xbmc.executebuiltin('StartAndroidActivity(%s)' % moving.NEW_APP)
        return
    version = re.search(r'API level (\d+)', xbmc.getInfoLabel('System.OSVersionInfo') or '')
    if version and int(version.group(1)) < 24:
        return xbmcgui.Dialog().ok(NEW_BUILD, TOO_OLD)
    if not xbmcgui.Dialog().yesno(NEW_BUILD, BESIDE, LATER, GET):
        return
    # (the same kind as this Kodi: what runs here runs there)
    xbmc.executebuiltin('StartAndroidActivity("","android.intent.action.VIEW","","%s")' % (APK % (struct.calcsize('P') * 8)))
    if not (monitor or xbmc.Monitor()).waitForAbort(5) and _in_front():
        xbmcgui.Dialog().ok(NEW_BUILD, BY_HAND)


def after_note(number, later=False):
    """The news of the build have just told about the new app: whoever reads that on a device it is made for gets it from there, once.
    later: they were read at an earlier start. A Wizard brings its successor and then shows the news itself, in one and the same start,
    and the one before 0.5.123 knew of no question: it comes at the next start, when nobody is pressing anything."""
    here = xbmc.getCondVisibility
    asked = os.path.join(CONFIG.PLUGIN_DATA, 'new_app_asked')
    if number < NOTE or povil_place.inside() or not xbmc.getInfoLabel('System.BuildVersion').startswith('21.') or os.path.exists(asked):
        return
    if here('System.Platform.Android'):
        version = re.search(r'API level (\d+)', xbmc.getInfoLabel('System.OSVersionInfo') or '')
        if version and int(version.group(1)) < 24 or _new_app_here():
            return
    else:
        from resources.libs import app_update
        if not here('System.Platform.Windows') or _new_app_here_pc() or not app_update.fits():
            return
    if later:
        from resources.libs import mali_subtitles
        monitor, home = xbmc.Monitor(), xbmcgui.Window(10000)
        while not mali_subtitles._at_rest(here, home):
            if monitor.waitForAbort(1):
                return
    try:
        os.makedirs(CONFIG.PLUGIN_DATA, exist_ok=True)
        with open(asked, 'w', encoding='utf-8') as mark:
            mark.write(str(number))
    except OSError as error:
        say('the question about the new app leaves no mark: %s' % error)
        if later:           # (it would come at every start)
            return
    new_app()


def _new_app_pc(monitor):
    """Windows: the Wizard brings the installer itself, as the app does with its own next number (app_update.py)."""
    from resources.libs import app_update
    if _new_app_here_pc():
        return xbmcgui.Dialog().ok(NEW_BUILD, ALREADY_PC)       # (Windows has one Kodi open at a time)
    if not app_update.fits():
        return xbmcgui.Dialog().ok(NEW_BUILD, TOO_OLD_PC)
    listed = None if app_update.of_the_store() else app_update.read()
    if not xbmcgui.Dialog().yesno(NEW_BUILD, BESIDE_PC % (BRING_PC if listed else PAGE_PC), LATER, GET if listed else OPEN):
        return
    if not listed or app_update.bring(listed, monitor, NEW_BUILD) is None:
        import webbrowser
        webbrowser.open('https://' + PAGE + '/')


def _new_app_here_pc():
    """Has the installer put the new build on this computer (windows.nsi, KEY)?"""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\KodiPOVIL22') as key:
            return os.path.isfile(os.path.join(winreg.QueryValueEx(key, 'Folder')[0], 'kodi.exe'))
    except (ImportError, OSError):
        return False


def _answered_path():
    return os.path.join(CONFIG.PLUGIN_DATA, 'moving_answered.json')


def _packing():
    return os.path.join(CONFIG.PLUGIN_DATA, 'moving')


def _answered():
    try:
        with open(_answered_path(), encoding='utf-8') as source:
            return {str(one) for one in json.load(source)}
    except (OSError, ValueError, TypeError):
        return set()


def _old_side(monitor):
    """Looks at one date every three seconds: the Music folder's, which changes when something is laid into it."""
    seen, music, often = None, _music(), {}
    _clean(music)
    shutil.rmtree(_packing(), ignore_errors=True)       # (of a package that was cut: everything, and not closed)
    while not monitor.abortRequested():
        try:
            now = os.stat(music).st_mtime_ns
        except OSError:
            now = seen
        if now != seen:
            known = _answered() | {ident for ident, count in often.items() if count >= OFTEN}
            waiting = [note for note in moving.notes(music) if note['id'] not in known]
            if not waiting:
                seen = now
            # (a note of nobody? Kodi reads the list of apps anew only when it comes back to the screen, and whoever has just installed
            # the app lays the note there a moment before that: so this looks again)
            elif _new_app_here():
                ident = waiting[0]['id']
                if xbmcgui.getCurrentWindowDialogId() == GALLERY:
                    xbmc.executebuiltin('Dialog.Close(%d,true)' % (GALLERY - 10000))
                if _at_rest(monitor, 30, lambda: os.path.exists(moving.note_path(music, ident)), ANYWHERE):
                    often[ident] = often.get(ident, 0) + 1
                    _answer(music, waiting[0], monitor)
        if monitor.waitForAbort(3):
            return


def _new_app_here():
    try:
        return moving.NEW_APP in xbmcvfs.listdir('androidapp://sources/apps/')[1]
    except Exception:
        return False


def _clean(music):
    """A package whose note is gone, or too old, has done its work."""
    waiting = {note['id'] for note in moving.notes(music)}
    try:
        names = os.listdir(music)
    except OSError:
        return
    for name in names:
        ident = name[len('kodi-povil-'):-len('.mp3')]
        if name.startswith('kodi-povil-') and name.endswith('.mp3') and len(ident) == 16 and ident not in waiting:
            try:
                os.remove(os.path.join(music, name))
            except OSError:
                pass


def _settled(ident):
    """This note has its answer. (Written at the end: a build that is closed in the middle asks again.)"""
    known = _answered()
    os.makedirs(CONFIG.PLUGIN_DATA, exist_ok=True)
    with open(_answered_path(), 'w', encoding='utf-8') as out:
        json.dump(sorted(known - {ident})[-20:] + [ident], out)


def _answer(music, note, monitor):
    yes = _question(HEADING_THERE, ASKED, NO, YES)
    say('the app asked (%s): %s' % (note['id'], {True: 'yes', False: 'no', None: 'the window was closed'}[yes]))
    if yes is None:
        return
    if not yes:
        _settled(note['id'])
        moving.refuse(music, note['id'])
        return _tidy(music, note, monitor)
    window, home = _Progress(HEADING_THERE, PACKS), _places()[0]
    try:
        # as things are now: Kodi 21 keeps its settings in memory, and the app cannot tell a choice from a default by itself
        from resources.libs import build_profiles, build_skin, inside_app
        build_skin.persist_live_settings()
        if build_profiles.is_master():
            inside_app.remember()
        begun = time.monotonic()
        moving.pack(home, music, note, _packing(), _parts(), window)
        say('packed in %.0f s: %.1f MB' % (time.monotonic() - begun, os.path.getsize(moving.pack_path(music, note['id'])) / 1e6))
        window.text(PACKS, 100)
        _settled(note['id'])
        xbmc.executebuiltin('StartAndroidActivity(%s)' % moving.NEW_APP)
    except _KodiCloses:
        say('Kodi closes: it asks again at the next start')
    except Exception as error:
        window.close()
        _settled(note['id'])
        moving.refuse(music, note['id'])
        _told(error, HEADING_THERE)
    finally:
        window.close()
        shutil.rmtree(_packing(), ignore_errors=True)
    _tidy(music, note, monitor)


def _tidy(music, note, monitor):
    """The app takes its note away when it has read the answer; the answer leaves then."""
    end = time.monotonic() + moving.FRESH
    while time.monotonic() < end and os.path.exists(moving.note_path(music, note['id'])):
        if monitor.waitForAbort(5):
            return
    _clean(music)


def watch(settled=lambda: True):
    """In a thread of the Wizard's service, on Android, and in the app on Windows. The app asks in its first profile; the old build answers
    in every one that is not a child's. settled(): is the app's own first start behind it?"""
    if not xbmc.getCondVisibility('System.Platform.Android') and not (moving_pc.here() and povil_place.inside()):
        return
    from resources.libs import build_profiles
    from resources.libs.patches import profile_age_guard
    inside = povil_place.inside()
    if profile_age_guard.active_policy() is not None or inside and not build_profiles.is_master():
        return _asks(False) if inside else None
    try:
        if inside:
            _new_side(xbmc.Monitor(), settled)
        else:
            _old_side(xbmc.Monitor())
    except Exception as error:
        say('%s: %s' % (type(error).__name__, error), xbmc.LOGERROR)
