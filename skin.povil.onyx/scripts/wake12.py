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
import sys
import threading
import time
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
        except Exception as why:
            xbmc.log('[Onyx] awake: early: %r' % why, xbmc.LOGWARNING)


def pictures(titles):
    """Posters that were never seen on this device (it is new, or a film came into the ranking overnight) are fetched as soon as it is known who will stand there, not only
    when the home has been drawn: those in the middle first. One that is here already costs a look into Kodi's own list of pictures."""
    for n in dict.fromkeys(n % len(titles) for n in (0, 1, -1, 2, -2)):
        for kind in ('fanart.poster' if not n else 'poster').split('.')[::-1]:
            where = titles[n].getArt(kind)
            if ear.abortRequested():
                return
            if where.startswith('http'):
                try:
                    xbmcvfs.File('image://%s/' % quote(where, safe='')).close()
                except Exception as why:
                    xbmc.log('[Onyx] awake: picture: %r' % why, xbmc.LOGWARNING)


def door(home):
    """The opening is over: its letters stand (inf.stood, Home.xml), and the films do too."""
    end = time.time() + 12
    while time.time() < end and not home.getProperty('inf.seen') and not ear.abortRequested():
        if home.getProperty('inf.stood'):
            if xbmcvfs.exists(RING) and not xbmc.getCondVisibility(QUIET):
                xbmc.playSFX(RING)
            home.setProperty('inf.seen', '1')
            xbmc.executebuiltin('CancelAlarm(inf.open,silent)')
            break
        time.sleep(.03)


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
    end = time.time() + 12
    while not home.getProperty('inf.seen') and time.time() < end and not ear.abortRequested():
        time.sleep(.05)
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
    try:
        sys.setswitchinterval(.001)     # all the scripts in Kodi take turns; with a short turn whoever has little to say is heard at once
    except Exception:
        pass
    helpers, whose, there, alone = [], xbmcvfs.translatePath(WHO) if early else None, False, False

    def made(titles=()):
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
            kept[0].start()
        import first_row
        there = first_row.prepare(made, picker) if early else first_row.prepare(made)
    except (ImportError, RuntimeError):         # (a Wizard that does not know it yet)
        alone = True
    except (OSError, TypeError):
        pass
    made()
    home = Window(10000)
    if early and not chosen(home):
        return
    if alone:                                   # nobody else takes away the window that holds Kodi's services back until the first row is there (Custom_1186_First.xml)
        if not home.getProperty('povil.rows.last'):
            home.setProperty('povil.rows.last', '0')        # (it is not there yet: then it goes as it comes)
        xbmc.executebuiltin('Dialog.Close(1186,true)')
    if there:
        threading.Thread(target=door, args=(home,), name='OnyxDoor', daemon=True).start()
    else:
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
