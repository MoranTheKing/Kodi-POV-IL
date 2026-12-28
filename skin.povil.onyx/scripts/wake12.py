# -*- coding: utf-8 -*-
"""Startup.xml, the window before the home, starts this, and it is awake as long as the home is.
Kodi reads the home for half a second on a strong computer and for three seconds and more on a slow box, and Python has nothing to do meanwhile. So in that time
    the home's first row is made (first_row.py of the build's Wizard: the titles lie ready when Kodi asks for them),
    the script of the giants is read (five5.py) and told who will stand in that row: whoever was drawn at an earlier start stands in the home's first picture,
and when the home is there, this ends the opening the moment its letters stand and the films are in their places, with its sound, and lives on as the home's two
living scripts: five5.py and, a little later, deep62.py. A Python of their own for each would have to wake up first, together with those of all the services, and on a
slow box that was twelve seconds in which nobody stepped out of the poster.
What has to be looked after once at every start is done here too (chores), and so is the greeting of Onyx 5: each of these used to wake up a Python of its own, all of
them in the very second in which the home comes up and its pictures are fetched.
Most viewers begin at "who is watching", and there it begins with that screen (LoginScreen.xml, with login_warm.py as its word): what can be made for the one who was there before
is made while they look for themselves, and lies ready when they press. Somebody else's is made as soon as Kodi has opened their profile.
Where this does not run (a children's profile, a build that is not known here yet) the skin's timers start them as ever (Timers.xml, povil_go).
Startup.xml has already taken their places (five.run, d.run and inf.chores are "awake", inf.voice is 1), so nobody else starts them or ends the opening; what could not
be read here is started the old way."""
import os
import re
import sys
import threading
import time
import zlib
from urllib.parse import quote

import xbmc
import xbmcgui
import xbmcvfs

import ask62                # (before anything is read, here or in what is loaded later)
if 'login_warm.py' not in sys.argv[1:]:
    ask62.late.append(False)        # (Kodi reads the home now, and this one is here before anybody can say that it closes: no question. At "who is watching" somebody may leave at once)
RING = 'special://skin/sounds/onyx/open.wav'
QUIET = 'Skin.HasSetting(Onyx5Quiet) | Skin.HasSetting(Night5)'
AWAKE = 'awake'
CHORES = 'inf.chores'
EARLY = 'inf.early'         # somebody is awake already, and who: Startup.xml starts nobody else, and clears it
INSIDE = 'special://xbmc/system/povil-inside.json'          # Kodi 22 as our own app
ROOM = 'special://profile/addon_data/skin.povil.onyx/'
WAS = ROOM + 'home.jpg'     # the home as it was seen first at an earlier start, in half the light: what the next start shows until the living one is there (slim12.py, was)
FIRST_SEEN = 'special://home/media/splash.jpg'      # and where Kodi looks for the first thing that it shows, before there is a skin (Util.cpp, GetSplashPath: the same in 21 and 22)
LIGHT = .72
CALM = ('Window.IsActive(home) + String.IsEqual(Window(home).Property(povil.tab),movies) + !System.HasActiveModalDialog + !Player.HasMedia + !Window.IsVisible(notification) + '
        '!Window.IsVisible(busydialog) + !Window.IsVisible(busydialognocancel) + !Window.IsVisible(extendedprogressdialog)')
# the first row stands at its first film (it comes from right to left, and the skin's timer povil_rtl_5011 takes it to its other end)
FIRST = ('Window.IsActive(home) + Integer.IsGreater(Container(5011).NumItems,0) + !Container(5011).IsUpdating + ![String.IsEqual(Container(5011).ListItemAbsolute(0).Property(povil_rtl),1) + '
         'Integer.IsGreater(Container(5011).ListItem.Property(povil_rank),1)]')
TURN = 'Window.IsVisible(home) + String.IsEqual(Window(home).Property(povil.tab),movies) + String.IsEmpty(Window(home).Property(povil.top.used.5011)) + !Control.HasFocus(5011) + !Container(5011).IsUpdating + Integer.IsGreater(Container(5011).NumItems,1) + String.IsEqual(Container(5011).ListItemAbsolute(0).Property(povil_rtl),1) + Integer.IsGreater(Container(5011).ListItem.Property(povil_rank),1)'                   # when that timer does it (filled in by slim12.py)
CHIPS = 'String.IsEqual(Skin.String(Wide5),b) + Window.IsActive(home) + !System.HasActiveModalDialog + Control.IsVisible(9100) + !String.IsEmpty(System.CurrentControlId) + !ControlGroup(8690).HasFocus() + String.IsEmpty(Window(home).Property(povil.hub.enter)) + String.IsEqual(Window(home).Property(povil.tab),movies) + !String.IsEqual(Window(home).Property(povil.chips.at),movies)'                  # and on a phone, where the buttons are seen at once: when the timer povil_chips_movies takes them to their beginning (the same)
MOVE = .42                  # as long the wall needs to go from the last film to the first
# somebody has gone into that row, or to another part of the home
HANDS = ('Window.IsActive(home) + [Control.HasFocus(5011) | !String.IsEmpty(Window(home).Property(povil.top.used.5011)) | '
         '!String.IsEqual(Window(home).Property(povil.tab),movies)]')
ME = '%.6f' % time.time()
WHO = 'special://profile/'
WHEN = {                    # what is looked after at a start, and when there is a need for it
    'look': 'String.IsEmpty(Window(home).Property(living.whole))',
    'hello': '!Skin.HasSetting(Hello5) + !Skin.HasSetting(LivingOnyx3) + !Skin.HasSetting(LivingClassic) + !Skin.HasSetting(POVILChild) + !Skin.HasSetting(LivingOnyx4)',
    'touch': 'System.Platform.Android + !Skin.HasSetting(POVILChild) + !String.IsEqual(Window(home).Property(povil.touch),all)',
    'profile': '![!Skin.HasSetting(POVILChild) + !String.IsEqual(Window(home).Property(POVIL.ChildProfile),true) + !Player.HasVideo + [Skin.HasSetting(StudioPreview) | Skin.HasSetting(Onyx2LowMotion) | [System.AddonIsEnabled(plugin.program.kodipovilwizard) + String.IsEmpty(Window(home).Property(povil.community.movie))]]]',
    'guests': 'Window.IsActive(home) + !Skin.HasSetting(LivingClassic) + [!String.IsEqual(Window(home).Property(living.guests.pov),System.AddonVersion(plugin.video.pov)) | !String.IsEqual(Window(home).Property(living.guests.umb),System.AddonVersion(plugin.video.umbrella)) | !String.IsEqual(Window(home).Property(living.guests.subs),System.AddonVersion(service.subtitles.kodipovilai))]',
}
Window = xbmcgui.Window
living, kept = {}, []       # the living scripts; the threads that have to end before this script may
figures = []                # whose figure lay here when this start began (five5.py: statues, giants)
over = []                   # the home has its first row (free)
ear = xbmc.Monitor()        # (from the first moment: a monitor that is made after Kodi has said that it closes never hears of it. And Kodi 21 says it to the thread that made it: this one has to listen, for all of them)


class Waiting:
    """A window that is taken hold of when it is first needed. (Kodi gives nobody a window while it reads the home.)"""
    def __init__(self, number):
        self._number = number

    def __getattr__(self, name):
        does = getattr(Window(self._number), name)
        setattr(self, name, does)
        return does


def read(name):
    try:
        living[name] = __import__(name)
    except Exception as why:
        xbmc.log('[Onyx] awake: %s: %r' % (name, why), xbmc.LOGWARNING)
    return living.get(name)


def giants(titles):
    """The giants' script, and who of the first row is ready."""
    xbmcgui.Window = Waiting
    try:
        five = read('five5')
    finally:
        xbmcgui.Window = Window
    if five and titles:
        try:
            five.early(titles)
            figures[:] = [Window(10000).getProperty('five.' + kind) for kind in 'sb']
        except Exception as why:
            xbmc.log('[Onyx] awake: early: %r' % why, xbmc.LOGWARNING)


def pictures(titles, places=(0, 1, -1, 2, -2)):
    """Posters that were never seen on this device (it is new, or a film came into the ranking overnight) are fetched as soon as it is known who will stand there, not only
    when the home has been drawn: those in the middle first. One that is here already costs a look into Kodi's own list of pictures."""
    for n in dict.fromkeys(n % len(titles) for n in places):
        for kind in ('fanart.poster' if not n else 'poster').split('.')[::-1]:
            where = titles[n].getArt(kind)
            if ear.abortRequested():
                return
            if where.startswith('http'):
                try:
                    xbmcvfs.File('image://%s/' % quote(where, safe='')).close()
                except Exception as why:
                    xbmc.log('[Onyx] awake: picture: %r' % why, xbmc.LOGWARNING)


def beat(home):
    """Kodi's main thread has come round: what it had to draw before this is drawn. (Two threads wait like this at the same time: each has a word of its own)"""
    mine, me = 'inf.beat.' + threading.current_thread().name, '%.6f' % time.time()
    xbmc.executebuiltin('SetProperty(%s,%s,home)' % (mine, me))
    end = time.time() + 5
    while home.getProperty(mine) != me and time.time() < end and not ear.abortRequested():
        time.sleep(.01)


def free():
    """Kodi's other services may begin. Custom_1186_First.xml holds them back until the first row is there AND drawn: a dozen of them that wake up together made the home's first pictures,
    in which every letter of it is made, twice as long (test Android, 28 Dec 2026). Kodi itself takes the row to its first film as that dialog closes. (Whoever answers the row says so,
    pov_list_snapshot.stamp. When nobody does the dialog waits six seconds and goes by itself.)"""
    home, end = Window(10000), time.time() + 30
    while not home.getProperty('povil.rows.last') and time.time() < end and not ear.abortRequested():
        time.sleep(.03)
    time.sleep(.05)             # (from the answer to the list)
    beat(home)
    beat(home)
    xbmc.executebuiltin('Dialog.Close(1186,true)')
    over.append(True)           # (and when nobody has asked for ours by now, nobody will: the list was quicker than this script, on a device that was busy)
    give_up = getattr(sys.modules.get('first_row'), 'give_up', None)
    if give_up:
        give_up()


def door(home):
    """The opening is over: its letters stand (inf.stood, Home.xml), and the films do too."""
    end = time.time() + 12
    if home.getProperty('inf.was'):         # (there is none: the home as it was hangs in front of the living one until that one stands as it will. Then the lights go up)
        late = False
        while time.time() < end and home.getProperty('inf.was') and not xbmc.getCondVisibility('[%s] | [%s]' % (FIRST, HANDS)) and not ear.abortRequested():
            if TURN and xbmc.getCondVisibility(TURN):
                xbmc.executebuiltin('Skin.TimerStart(povil_rtl_5011)')
            late = True
            time.sleep(.03)
        if late:                # (else it stood there already in the picture that Kodi has just drawn)
            stands = time.time()
            if CHIPS and xbmc.getCondVisibility(CHIPS):
                xbmc.executebuiltin('Skin.TimerStart(povil_chips_movies)')
            beat(home)
            # Kodi has just taken the row from its last film to its first, and the wall goes there with both of them in colour: whoever took the picture away now saw two films in one
            pause(stands + MOVE - time.time(), lambda: home.getProperty('inf.was') and not xbmc.getCondVisibility(HANDS))
        home.clearProperty('inf.was')
        xbmc.executebuiltin('CancelAlarm(inf.was,silent)')
        return
    while time.time() < end and not home.getProperty('inf.seen') and not ear.abortRequested():
        if home.getProperty('inf.stood'):
            if xbmcvfs.exists(RING) and not xbmc.getCondVisibility(QUIET):
                xbmc.playSFX(RING)
            home.setProperty('inf.seen', '1')
            xbmc.executebuiltin('CancelAlarm(inf.open,silent)')
            break
        time.sleep(.03)


def forget():
    """No picture: the next start has an opening."""
    if xbmc.getInfoLabel('Skin.String(HomeWas)'):
        xbmc.executebuiltin('Skin.Reset(HomeWas)')
    drop(WAS)
    if noted(FIRST_SEEN).startswith('home'):
        drop(FIRST_SEEN)


def drop(name):
    try:
        os.remove(xbmcvfs.translatePath(name))
    except OSError:
        pass


def noted(name):
    """What such a picture shows: it is written into it. ('': there is none, or it is not ours. A device that lost its power may have half of one: that is no picture, but it is ours)"""
    path = xbmcvfs.translatePath(name)
    try:
        with open(path, 'rb') as one:
            said = re.search(rb'povil:([a-z]+ [0-9a-f]{8})', one.read(4096))
    except OSError:
        return ''
    return said[1].decode() + ('' if finished(path) else ', half of it') if said else ''


def finished(path):
    """All of a picture is there: a JPEG says so in its last two bytes."""
    try:
        with open(path, 'rb') as one:
            one.seek(-2, 2)
            return one.read() == b'\xff\xd9'
    except OSError:
        return False


def looks():
    """What has been set in the skin: a tab that was hidden is not in the picture any more."""
    import xml.etree.ElementTree as ET
    try:
        said = ET.parse(xbmcvfs.translatePath(ROOM + 'settings.xml')).getroot()
    except (OSError, ET.ParseError):
        return ''
    own = ('povilbar', 'povilhide', 'povilchip', 'povilrow', 'povilslot', 'poviltab', 'povilordered', 'wide5', 'focuscolor', 'onyx2lowmotion', 'studioprivacy', 'showclock', 'night5')
    return '|'.join(sorted('%s=%s' % (x.get('id'), x.text) for x in said if x.text and x.text != 'false' and (x.get('id') or '').lower().startswith(own)))


def hang(source, name, note, light=1., words=''):
    """A picture of the screen for the next start: in less light, no wider than it has to be, and what it shows is written into it. (words: in the place of the clock, which cannot be in it)"""
    from PIL import Image
    path = xbmcvfs.translatePath(name)
    with Image.open(xbmcvfs.translatePath(source)) as one:
        one = one.convert('RGB')
    if one.width > 1920:
        one = one.resize((1920, round(one.height * 1920 / one.width)), Image.BILINEAR)
    if light < 1:
        one = one.point([int(v * light + .5) for v in range(256)] * 3)
    if words:
        try:
            from PIL import ImageDraw, ImageFont
            k = one.height / 1080
            ImageDraw.Draw(one).text((one.width / 2 + (143 - 960) * k, 53 * k), words[::-1], fill=(176, 174, 170), anchor='lm',
                                     font=ImageFont.truetype(xbmcvfs.translatePath('special://skin/fonts/OnyxUI-Light.ttf'), round(40 * k)))
        except (ImportError, OSError, ValueError):
            pass                        # (a picture without a word is one as well)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path + '.new', 'wb') as new:
            one.save(new, 'JPEG', quality=88, comment=('povil:' + note).encode())
            new.flush()
            os.fsync(new.fileno())
        os.replace(path + '.new', path)
    finally:
        drop(name + '.new')


def safely(does, *what):
    """Nobody misses it when it does not work."""
    try:
        does(*what)
    except Exception as why:
        xbmc.log('[Onyx] awake: %s: %r' % (does.__name__, why), xbmc.LOGWARNING)


def pause(seconds, busy=lambda: True):
    """A moment, or less: Kodi may close meanwhile, or what is waited for is done."""
    end = time.time() + seconds
    while busy() and time.time() < end and not ear.abortRequested():
        time.sleep(.05)


def camera(home, row, helpers=()):
    """What the next start shows first: this home, as it stands when it is seen first. Kodi takes the picture itself, without the clock, and the big name falls when it has been taken. Only
    where Kodi 22 is our own app; only when the last picture shows something else (other films, or a figure that was not drawn yet); and only as long as nobody has touched a key."""
    begun = time.time()
    if not xbmcvfs.exists(INSIDE):
        return forget()                 # (there is one all the same when somebody has brought their settings along from there)
    if home.getProperty('povil.tab') != 'movies' or xbmc.getCondVisibility('Skin.HasSetting(StudioResumeFirst) | Skin.HasSetting(POVILChild)'):
        return forget()                 # (whoever begins with what they have not finished yet sees something new every time)
    asked = xbmc.getCondVisibility('System.HasLoginScreen | System.HasLocks')         # (Kodi begins with "who is watching" then. And who has a code wants to be asked for it before anything is seen)
    if asked and noted(FIRST_SEEN).startswith('home'):
        drop(FIRST_SEEN)
    if not row:                         # (the films came another way: what is kept stays as it is. Another skin has taken it down from there meanwhile: it hangs again)
        key = noted(WAS)
        if not asked and key and key[5:] == xbmc.getInfoLabel('Skin.String(HomeWas)') and not noted(FIRST_SEEN).startswith('home'):
            pause(9)
            if not ear.abortRequested():
                hang(WAS, FIRST_SEEN, key, words='רק רגע…')
        return
    for helper in helpers:
        helper.join()
    key = 'home %08x' % zlib.crc32('|'.join([xbmc.getInfoLabel('System.AddonVersion(skin.povil.onyx)'), looks()] + figures + [title.getLabel() for title in row]).encode('utf-8', 'replace'))
    path = xbmcvfs.translatePath(WAS)
    if not (xbmc.getInfoLabel('Skin.String(HomeWas)') == key[5:] and noted(WAS) == key and 0 < time.time() - os.path.getmtime(path) < 3 * 86400):
        new = ROOM + 'home_new.jpg'

        def alone():                    # (a key was pressed: there will be no picture, and nobody waits for the big name because of it)
            return xbmc.getGlobalIdleTime() >= int(time.time() - begun)

        def calm():
            return alone() and xbmc.getCondVisibility(CALM) and not ear.abortRequested()
        home.setProperty('inf.shot', '1')
        try:
            pause(begun + 14 - time.time(), lambda: alone() and (not home.getProperty('inf.seen') or home.getProperty('inf.was')))
            posters = threading.Thread(target=pictures, args=(row, range(-4, 5)), name='OnyxPosters', daemon=True)
            if alone():
                posters.start()         # (all that stands on the wall: an empty place would be seen at every start)
            pause(4, lambda: posters.is_alive() and alone())
            pause(1.1, alone)
            if posters.is_alive() or not calm() or not shot(home, new):
                return
        finally:
            home.clearProperty('inf.shot')
        try:
            if not calm():              # (somebody was quicker: who knows what it shows)
                return
            hang(new, WAS, key, LIGHT)
        finally:
            drop(new)
        xbmc.executebuiltin('Skin.SetString(HomeWas,%s)' % key[5:])
        xbmc.log('[Onyx] awake: a picture of the home, %d KB' % (os.path.getsize(path) >> 10), xbmc.LOGINFO)
    if not asked and noted(FIRST_SEEN) != key:
        hang(WAS, FIRST_SEEN, key, words='רק רגע…')


def shot(home, name):
    """Kodi takes a picture of the whole screen, without the clock and the mouse's pointer. True: it is there."""
    path = xbmcvfs.translatePath(name)
    home.setProperty('inf.shot', '2')
    time.sleep(.12)
    drop(name)
    xbmc.executebuiltin('TakeScreenshot(%s)' % name)
    pause(4, lambda: not finished(path))
    return finished(path)


def deep(home, whose=None):
    """The second living script has nothing to say in the first moment: it is read when the giant and its name stand. (whose: it was read at "who is watching", for this profile.)"""
    end = time.time() + 4
    while time.time() < end and not home.getProperty('five.at') and not ear.abortRequested():
        time.sleep(.1)
    if ear.abortRequested() or home.getProperty('d.run') != AWAKE:
        return
    if whose and 'deep62' in living and whose != xbmcvfs.translatePath(WHO):
        import importlib
        living['deep62'] = importlib.reload(living['deep62'])           # (it knows its folder from the moment it is read)
    if read('deep62'):
        living['deep62'].main()
    else:
        xbmc.executebuiltin('RunScript(special://skin/scripts/deep62.py)')


def profile():
    """A profile that was cut short while it was made: the Wizard's own script for it."""
    import runpy

    import povil_place
    wizard = povil_place.addon('plugin.program.kodipovilwizard')
    path = os.path.join(wizard, 'profile_bootstrap.py')
    if os.path.isfile(path):
        mine, sys.argv = sys.argv, [path]
        sys.path.insert(0, wizard)
        try:
            runpy.run_path(path, run_name='__main__')
        finally:
            sys.path.remove(wizard)
            sys.argv = mine


def fingers():
    import onyx_tools
    onyx_tools.touch_keymap(False)
    Window(10000).setProperty('povil.touch', 'all')


def look():
    import look60
    look60.resume()


def guests():
    import look60
    look60.seen()       # (first: an update that lands in the middle is noticed again)
    look60.guests(xbmcvfs.translatePath('special://skin/'), look60.chosen() != 'classic')


def hello():
    import hello5
    hello5.main()


def chores(home):
    """One after another, when the opening is over and the home's own scripts have been read. The greeting stays open as long as somebody reads it: it has a thread of its own."""
    me = '%.6f' % time.time()
    if home.getProperty(CHORES) != AWAKE:
        return
    home.setProperty(CHORES, me)

    def do(name, does):
        try:
            if xbmc.getCondVisibility(WHEN.get(name, 'false')) and xbmc.getSkinDir() == 'skin.povil.onyx':
                does()
        except (Exception, SystemExit) as why:
            xbmc.log('[Onyx] awake: %s: %r' % (name, why), xbmc.LOGWARNING)
    pause(12, lambda: not home.getProperty('inf.seen') or home.getProperty('inf.was'))
    greeting = threading.Thread(target=do, args=('hello', hello), name='OnyxHello', daemon=True)
    greeting.start()
    kept.append(greeting)
    for wait, name, does in ((3, 'profile', profile), (.3, 'touch', fingers), (.3, 'look', look), (7, 'guests', guests)):
        if ear.waitForAbort(wait) or home.getProperty(CHORES) != me:         # (another profile was opened: its own awake script does all this)
            return
        do(name, does)
    home.clearProperty(CHORES)


def screen():
    """"Who is watching" stands there."""
    return not ear.abortRequested() and xbmc.getCondVisibility('Window.IsActive(loginscreen)')


def picker():
    """It does, and this is the one that is awake for it. (When somebody leaves, Kodi opens that screen up to three times: whoever came last goes on.)"""
    return screen() and Window(10000).getProperty(EARLY) == ME


def warm(helpers):
    """While that screen is open: the build's own script for it (it gives the list of faces the focus and reads the files the home will need), and then the second living script."""
    try:
        import login_warm
        login_warm.main()
    except Exception as why:
        xbmc.log('[Onyx] awake: warm: %r' % why, xbmc.LOGWARNING)
    while picker() and not helpers:
        ear.waitForAbort(.1)
    if helpers:
        helpers[0].join()
        if picker():
            read('deep62')


def chosen(home):
    """Startup.xml has opened the home of whoever was chosen, and has said who runs there. False: their profile has another skin, somebody else is awake, or Kodi closes."""
    end = time.time() + 60
    while home.getProperty(EARLY) and not ear.abortRequested():
        if home.getProperty(EARLY) != ME:
            return False
        if screen():
            end = time.time() + 60
        elif time.time() > end or xbmc.getSkinDir() != 'skin.povil.onyx':
            home.clearProperty(EARLY)
            return False
        ear.waitForAbort(.1)
    return not ear.abortRequested()


def main():
    early = 'login_warm.py' in sys.argv[1:]
    if early:
        if not screen():
            return                      # (somebody was chosen before Python was awake: Startup.xml starts this anew)
        Window(10000).setProperty(EARLY, ME)
        if xbmcvfs.exists(INSIDE):
            Window(10000).setProperty('inf.inside', '1')            # (the window before the home may look for the picture of whoever will be chosen)
            if noted(FIRST_SEEN).startswith('home'):
                drop(FIRST_SEEN)        # (Kodi begins with this screen from now on. Where it does not, somebody has only gone out: their home hangs it up again)
    try:
        sys.setswitchinterval(.001)     # all the scripts in Kodi take turns; with a short turn whoever has little to say is heard at once
    except Exception:
        pass
    helpers, whose, there, row = [], xbmcvfs.translatePath(WHO) if early else None, False, []
    if not early:                       # (after "who is watching" nobody is held back: the services began with the choice)
        kept.append(threading.Thread(target=free, name='OnyxFree', daemon=True))
        kept[-1].start()

    def made(titles=()):
        row[:] = titles or row
        if titles or not helpers:       # (at "who is watching" they may be made a second time, for somebody else)
            helpers.append(threading.Thread(target=giants, args=(list(titles),), name='OnyxGiants', daemon=True))
            helpers[-1].start()
            if titles:
                threading.Thread(target=pictures, args=(list(titles),), name='OnyxPictures', daemon=True).start()
    try:
        import xbmcaddon
        wizard = xbmcvfs.translatePath(xbmcaddon.Addon('plugin.program.kodipovilwizard').getAddonInfo('path'))
        sys.path.append(os.path.join(wizard, 'resources', 'libs', 'patches'))
        if early:
            sys.path.append(wizard)
            kept.append(threading.Thread(target=warm, args=(helpers,), name='OnyxWarm', daemon=True))
            kept[-1].start()
        import first_row
        there = first_row.prepare(made, picker) if early else not over and first_row.prepare(made)
    except (ImportError, RuntimeError, OSError, TypeError):         # (a Wizard that does not know it yet: the row comes as it comes)
        pass
    made()
    home = Window(10000)
    if early and not chosen(home):
        return
    was = home.getProperty('inf.was')
    if there or was:
        kept.append(threading.Thread(target=door, args=(home,), name='OnyxDoor', daemon=True))
        kept[-1].start()
    threading.Thread(target=safely, args=(camera, home, row if there else [], list(helpers)), name='OnyxCamera', daemon=True).start()
    if not there and not was:
        home.clearProperty('inf.voice')         # (the skin's timers end the opening when the row is there)
    for helper in helpers:
        helper.join()
    second = threading.Thread(target=deep, args=(home, whose), name='OnyxDeep', daemon=True)
    small = threading.Thread(target=chores, args=(home,), name='OnyxChores', daemon=True)
    kept.extend((second, small))
    second.start()
    small.start()
    if not ear.abortRequested() and home.getProperty('five.run') == AWAKE:
        if 'five5' in living:
            living['five5'].main()
        else:
            xbmc.executebuiltin('RunScript(special://skin/scripts/five5.py)')
    while kept:
        while kept[0].is_alive() and not ear.waitForAbort(.1):
            pass                    # (nobody else hears that Kodi closes)
        kept.pop(0).join()


if __name__ == '__main__':
    main()
