# -*- coding: utf-8 -*-
"""In the Kodi 22 app: the home screen first, then everybody else, one after another.

Kodi starts all services at the same moment as the home screen, and all their Python shares ONE core of the processor. On a
slow box the first row of films stood in that queue behind services that nobody needs yet (measured 27 Dec 2026: 58 seconds
after the home screen; the queue held YouTube's service, the pause helper, the shortcuts' icons and the subtitles' upkeep).

So those begin with wait(), before they load anything else. Each has its own turn, so many seconds after the last row was
answered, so that they do not all come together either; nobody begins while the remote is being pressed, and never later than
LONGEST. A service that a film or a trailer needs begins with it. While the "who is watching" screen is open none begins:
Kodi stops them all as soon as somebody is chosen, and starts them again.
The same file is in MoranSubs and in the shortcuts' add-on (tests/test_home_first.py keeps them the same)."""
import json
import time

MARK = 'special://xbmc/system/povil-inside.json'
ROWS = 'povil.rows.last'        # pov_list_snapshot.py: when a row was last answered
LONGEST, STEP = 40, .5
folders = {}                    # 'database' and 'thumbnails', as early() has found them
late = []                       # what closing() has found out


def early():
    """The first thing a service does, because of the moment when somebody else wants to watch: Kodi changes the profile, and before
    that its main thread stops all services, one after another, with two things in its hand (seen 28 Dec 2026, Kodi 22):
    1. its list of profiles. These two folders are named only by whoever may look into that list, and xbmcvfs.translatePath does not let
       go of Python while it waits, which Kodi needs to stop the next service: both stood still for ever. So they are asked for now.
    2. the turn to draw. xbmc.getCondVisibility waits for it, so each service that asked something just then was waited for, five seconds
       each. The same question through JSON-RPC is answered by the main thread itself, also while it waits for us.
    And Kodi says only once that a service has to end, to the monitors that are there. Many an add-on reads all its modules before it makes
    one (YouTube: two seconds on a strong computer), never heard of it, and was waited for, five seconds, and killed. So one is made now,
    and whichever comes later knows what this one has heard."""
    import xbmc
    import xbmcvfs
    if isinstance(getattr(xbmc, 'Monitor', None), type) and not hasattr(xbmc.Monitor, 'first'):
        ear = xbmc.Monitor()

        class Monitor(xbmc.Monitor):
            first = ear                 # (written here: Kodi 22 lets nobody change such a class afterwards)

            def abortRequested(self):
                return True in late or ear.abortRequested() or super().abortRequested()

            def waitForAbort(self, timeout=-1):
                return closing() or ear.abortRequested() or super().waitForAbort(timeout)
        xbmc.Monitor = Monitor
    for name in ('database', 'thumbnails'):
        folders[name] = xbmcvfs.translatePath('special://%s/' % name)
    direct = getattr(xbmc.getCondVisibility, 'direct', xbmc.getCondVisibility)

    def ask(condition):
        try:
            said = json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'XBMC.GetInfoBooleans', 'params': {'booleans': [condition]}})))
            return bool(said['result'][condition])
        except (KeyError, TypeError, ValueError):
            return direct(condition)
    ask.direct = direct
    xbmc.getCondVisibility = ask


def closing():
    """Kodi had said that it closes before this service began. On a slow box they all begin in the same second, and the Wizard's read its first line two seconds
    after that word: it did not know, and Kodi stood there for forty seconds (28 Dec 2026; Kodi 22 cannot even end it by force). But from that word on Kodi's main
    thread answers nobody any more, at once (seen on 21 and 22). Asked once, and only when the service has time: the answer of a Kodi that is busy may take a while."""
    import xbmc
    if not late:
        try:
            said = json.loads(xbmc.executeJSONRPC(json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'XBMC.GetInfoBooleans', 'params': {'booleans': ['true']}})))
            late.append('result' in said and not said['result'])
        except (AttributeError, TypeError, ValueError):
            late.append(False)
    return True in late


def wait(turn=1.5, needed=False, unless=''):
    """turn: seconds after the last row. needed: a film or a trailer cannot do without this service. unless: Kodi's own words for the
    moment in which the rows themselves wait for this service.
    False: Kodi is closing, and the service has nothing to begin."""
    import xbmc
    import xbmcgui
    import xbmcvfs
    early()
    if not xbmcvfs.exists(MARK):
        return True
    if closing():
        return False
    monitor, home, start = xbmc.Monitor(), xbmcgui.Window(10000), time.time()
    while 0 <= time.time() - start < LONGEST:           # (a box sets its clock in its first minute: then it is over)
        try:
            last = float(home.getProperty(ROWS) or 0)
        except ValueError:
            last = 0
        if last and not 0 <= time.time() - last < turn and xbmc.getGlobalIdleTime() >= 1:
            break
        if unless and xbmc.getCondVisibility(unless):
            break
        if needed and (home.getProperty('povil.tr.ask') or home.getProperty('povil.tr.on') or xbmc.getCondVisibility('Player.HasMedia')):
            break
        if xbmc.getCondVisibility('Window.IsActive(loginscreen)'):
            start = time.time()
        if monitor.waitForAbort(STEP):
            return False
    return not monitor.abortRequested()
