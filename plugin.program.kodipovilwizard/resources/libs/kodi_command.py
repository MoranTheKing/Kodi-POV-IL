# -*- coding: utf-8 -*-
"""One of Kodi's own commands, done to its end, without Kodi standing still.

``xbmc.executebuiltin(command, True)`` waits for Kodi's main thread and keeps the lock of all of Kodi's Python meanwhile
(21.3 and 22.0 alike: executebuiltin has no DelayedCallGuard). When Kodi is stopping a script in that moment - an add-on
that is updated or switched off - its main thread waits for the script, the script for the lock and the lock for the main
thread: "script didn't stop in 5 seconds - let's kill it", and the screen never moves again (seen in the memory of a
frozen Kodi 22, 27 Dec 2026). Here the command is handed over with a mark behind it, Kodi does them in that order, and the
lock is free while we look for the mark."""
import itertools
import os
import time

_numbers = itertools.count()


def finish(command, seconds=60):
    """True once Kodi has done the command, False when Kodi closes or it took too long (it may still come)."""
    import xbmc
    import xbmcgui
    home, monitor = xbmcgui.Window(10000), xbmc.Monitor()
    # several scripts, each with its own numbers, may be waiting at once
    mark = 'povil.done.%d.%x.%d' % (os.getpid(), id(monitor), next(_numbers))
    xbmc.executebuiltin(command)
    xbmc.executebuiltin('SetProperty(%s,1,home)' % mark)
    end = time.monotonic() + seconds
    while not home.getProperty(mark):
        if time.monotonic() > end or monitor.waitForAbort(.02):
            return False
    home.clearProperty(mark)
    return True
