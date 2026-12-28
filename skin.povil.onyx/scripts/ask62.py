# -*- coding: utf-8 -*-
"""Asking Kodi 21 something in a way that cannot bring it down.
Everything a skin or a script has ever asked about stands in one long list inside Kodi. A question that is new makes the list longer, and now and then the
whole list then moves to another place in memory. Kodi 22 locks it. Kodi 21 does not: when it moves while the screen is being drawn, Kodi is gone (it
happened twice in about sixty starts on 25 December 2026; both times a script had just asked something for the first time).
A condition is worked out while the screen stands still, so whatever this script has not asked before is first named in a condition, and only then read.
Every script of the skin that reads anything imports this first; from then on xbmc.getInfoLabel is the function below,
xbmc.executebuiltin the one after it, and xbmc.Monitor hears it when Kodi closes."""
import re
import xbmc
ask, known = xbmc.getInfoLabel, set()
PART = re.compile(r'\$(?:ESC)?INFO\[([^\],\[]+)')


def info(label):
    new = [x for x in dict.fromkeys(PART.findall(label) if '$' in label else [label]) if x and x not in known]
    if new:
        xbmc.getCondVisibility(' | '.join('String.IsEmpty(%s)' % x for x in new))
        known.update(new)
    return ask(label)


xbmc.getInfoLabel = info


run = xbmc.executebuiltin


def command(what, wait=False):
    """One of Kodi's own commands. When it has to be over before the script goes on (wait), the lock of all of Kodi's Python stays free meanwhile: Kodi keeps
    it for the whole wait, and stands still for good when it is stopping an add-on in that moment."""
    run(what)
    if wait:
        import time
        import xbmcgui
        home, mon = xbmcgui.Window(10000), xbmc.Monitor()
        mark, end = 'povil.done.ask.%x' % id(mon), time.monotonic() + 10
        run('SetProperty(%s,1,home)' % mark)
        while not home.getProperty(mark):
            if time.monotonic() > end or mon.waitForAbort(.01):
                return
        home.clearProperty(mark)


xbmc.executebuiltin = command


told = []       # (that Kodi closes. Not kept in the class: Kodi 22 lets nobody change one of its own)

if isinstance(getattr(xbmc, 'Monitor', None), type):
    class Ear(xbmc.Monitor):
        """Kodi 21 says "abortRequested" only to the scripts of an add-on. These here belong to the skin: for them it never came true, and when Kodi closed it stood there for
        five seconds for each one that was still waiting for something, before it killed it. What it tells everybody is System.OnQuit. That word reaches a monitor only in the
        thread that made it, and only when that one waits; so whoever hears it says it to all the monitors of the script."""
        def onNotification(self, sender, method, data):
            if method == 'System.OnQuit':
                told.append(method)

        def abortRequested(self):
            return bool(told) or super().abortRequested()

        def waitForAbort(self, timeout=-1):
            left = timeout if timeout > 0 else float('inf')
            while left > 0 and not self.abortRequested():
                if super().waitForAbort(min(left, .1)):
                    return True
                left -= .1
            return self.abortRequested()

    xbmc.Monitor = Ear
