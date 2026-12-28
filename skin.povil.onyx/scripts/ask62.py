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
late = []       # what closing() has found out


def gone():
    """From the moment in which Kodi says that it closes its main thread answers nobody any more, at once (seen on 21 and 22)."""
    try:
        said = xbmc.executeJSONRPC('{"jsonrpc":"2.0","id":1,"method":"XBMC.GetInfoBooleans","params":{"booleans":["true"]}}')
        return '"result"' in said and '"true"' not in said
    except (AttributeError, TypeError):
        return False


def closing():
    """Kodi had said that it closes before this script began. Asked once, when the script has time. (Who is awake while Kodi reads the home was there before anybody
    could say it, and an answer would come only when the home has been read: wake12.py writes False here itself.)"""
    if not late:
        late.append(gone())
        if late[0]:
            heard('closing')
    return True in late


def heard(word):
    """The first word that Kodi closes. In the app that carries the build inside (Kodi 22) its end is made sure of as well. (Whoever is told only "stop" may be the only one:
    then Kodi still answers. After System.OnQuit it is not asked: the answer would come when it has closed.)"""
    mine = [word]
    told.append(mine)
    if told[0] is mine:             # (two threads may hear it in the same moment: one of them is the first)
        try:
            import xbmcvfs
            if xbmcvfs.exists('special://xbmc/system/povil-inside.json') is True and (word in ('System.OnQuit', 'closing') or gone()):
                close_for_sure()
        except ImportError:
            pass


def close_for_sure(seconds=15):
    """Kodi 22 that closes may wait for ever for a job of its own: no window, but the application is still there, and does not open again. By now everything is saved, so if it
    is still there after a while the system ends it. No Python is alive by then to do it. (The Wizard has the same: resources/libs/common/closing.py.)"""
    try:
        import os
        if os.name != 'nt':
            import signal
            return signal.alarm(seconds)
        import ctypes
        from ctypes import wintypes
        system = ctypes.WinDLL('kernel32')
        system.GetModuleHandleW.restype = system.GetProcAddress.restype = ctypes.c_void_p
        system.GetProcAddress.argtypes = (ctypes.c_void_p, ctypes.c_char_p)
        system.CreateTimerQueueTimer.argtypes = (ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                                 wintypes.DWORD, wintypes.DWORD, wintypes.ULONG)
        end = system.GetProcAddress(system.GetModuleHandleW('kernel32'), b'TerminateProcess')
        system.CreateTimerQueueTimer(ctypes.byref(ctypes.c_void_p()), None, end, ctypes.c_void_p(-1), seconds * 1000, 0, 8)
    except Exception:           # (a system without it closes as it did before)
        pass


if isinstance(getattr(xbmc, 'Monitor', None), type):
    class Ear(xbmc.Monitor):
        """Kodi 21 says "abortRequested" only to the scripts of an add-on. These here belong to the skin: for them it never came true, and when Kodi closed it stood there for
        five seconds for each one that was still waiting for something, before it killed it. What it tells everybody is System.OnQuit. That word reaches a monitor only in the
        thread that made it, and only when that one waits; so whoever hears it says it to all the monitors of the script."""
        def onNotification(self, sender, method, data):
            if method == 'System.OnQuit':
                heard(method)

        def abortRequested(self):
            if not told and super().abortRequested():
                heard('abortRequested')         # (Kodi 22 says it to every monitor that is there at that moment. One that is made later learns it from them)
            return bool(told) or True in late

        def waitForAbort(self, timeout=-1):
            if closing():
                return True
            left = timeout if timeout > 0 else float('inf')
            while left > 0 and not self.abortRequested():
                if super().waitForAbort(min(left, .1)):
                    heard('waitForAbort')
                    return True
                left -= .1
            return self.abortRequested()

    xbmc.Monitor = Ear
