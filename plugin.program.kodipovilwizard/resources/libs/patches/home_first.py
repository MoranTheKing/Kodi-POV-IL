# -*- coding: utf-8 -*-
"""In the Kodi 22 app: the home screen first, then everybody else.

Kodi starts all services at the same moment as the home screen, and all their Python shares ONE core of the processor. On a
slow box the first row of films stood in that queue behind services that nobody needs yet (measured 27 Dec 2026: 58 seconds
after the home screen; the queue held YouTube's service, the pause helper, the shortcuts' icons and the subtitles' upkeep).

So those begin with wait(). It ends as soon as the rows are there, and at once when somebody may need them: something plays,
a trailer is asked for, or the "who is watching" screen is open and the box has nothing else to do. Never later than LONGEST.
The same file is in MoranSubs and in the shortcuts' add-on (tests/test_home_first.py keeps them the same)."""
import time

MARK = 'special://xbmc/system/povil-inside.json'
ROWS = 'povil.rows.last'        # pov_list_snapshot.py: when a row was last answered
SETTLE, LONGEST, STEP = 1.5, 40, .5


def wait():
    """False: Kodi is closing, and the service has nothing to begin."""
    import xbmc
    import xbmcgui
    import xbmcvfs
    if not xbmcvfs.exists(MARK):
        return True
    monitor, home, start = xbmc.Monitor(), xbmcgui.Window(10000), time.time()
    while 0 <= time.time() - start < LONGEST:           # (a box sets its clock in its first minute: then it is over)
        try:
            last = float(home.getProperty(ROWS) or 0)
        except ValueError:
            last = 0
        if last and not 0 <= time.time() - last < SETTLE:
            break
        if home.getProperty('povil.tr.ask') or home.getProperty('povil.tr.on') or xbmc.getCondVisibility('Player.HasMedia') or xbmc.getCondVisibility('Window.IsActive(loginscreen)'):
            break
        if monitor.waitForAbort(STEP):
            return False
    return not monitor.abortRequested()
