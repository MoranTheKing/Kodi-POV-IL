# -*- coding: utf-8 -*-
"""Kodi 22 that does not manage to close, in the app that carries the build inside.

Its main thread waits for all of Kodi's own jobs before it goes, and some of those never end: a picture on its way into its store waits for
another one that was cancelled (CTextureCache::CacheImage), and the weather tells the main thread that it has come and waits for an answer, in the
very moment in which that one has stopped listening (CWeatherManager::OnJobComplete; 28 Dec 2026, two closings of eighteen in the first seconds
on a slow box). There is no window any more, but the application is still there and does not open again. So the system is asked to end it, should
it still be there after a while. The skin's scripts are awake before any service of an add-on, and do the same (scripts/ask62.py)."""
import xbmc
import xbmcvfs

MARK = 'special://xbmc/system/povil-inside.json'
SWAP = 'special://profile/addon_data/plugin.program.kodipovilwizard/live_swap.json'         # live_update.plan_path(): it stands there while add-ons change places
going = False           # live_update.put_in(): this Wizard gives its place to a newer one. (The file may be gone by then: Kodi stops one service after the other, the Wizard last.)


def now():
    """Kodi itself is closing; it is not just this service that has to stop. From that word on its main thread answers nobody any more, at once
    (seen on 21 and 22). To be asked only after "stop" was heard: whoever asks before it waits for a Kodi that may be busy."""
    try:
        said = xbmc.executeJSONRPC('{"jsonrpc":"2.0","id":1,"method":"XBMC.GetInfoBooleans","params":{"booleans":["true"]}}')
        return '"result"' in said and '"true"' not in said
    except (AttributeError, TypeError):
        return False


def make_sure():
    """This service has heard that it has to stop. When that is only because an update of the Wizard goes in, Kodi must not be asked: its main thread waits
    until the service has ended (CScriptInvocationManager::Stop() keeps the list of all scripts for itself), and the service waited for its answer. The
    screen stood still for 5 s, until Kodi ended the service by force, and for good when Onyx's clock opened in that moment
    (live_swap.hold_the_clock; the test Android, 1 Jan 2027)."""
    if not going and xbmcvfs.exists(MARK) is True and xbmcvfs.exists(SWAP) is not True and now():
        close_for_sure()


def patient():
    """While add-ons change places Kodi's main thread waits for the one that is being stopped, and answers nobody: a thread of ours that asked it something
    just then held the whole screen for the same five seconds (the Wizard asks twice a second who is watching; the test Android, 1 Jan 2027). So our
    questions wait until the change is over, or until we are the ones who have to go."""
    import xbmcgui
    straight = xbmc.getCondVisibility
    if hasattr(straight, 'patient'):
        return

    left = []                           # a mark that somebody left behind (another profile was chosen just then) makes one question wait, not each of them

    def ask(condition):
        home, ear = xbmcgui.Window(10000), None
        for _ in range(150):            # (fifteen seconds)
            if not home.getProperty('povil.live.on'):
                left.clear()
                break
            if left:
                break
            ear = ear or xbmc.Monitor()
            if ear.waitForAbort(.1):
                return False
        else:
            left.append(True)
        return straight(condition)
    ask.patient = True
    ask.direct = getattr(straight, 'direct', straight)      # (patches/home_first.py: early)
    xbmc.getCondVisibility = ask


def close_for_sure(seconds=15):
    """Kodi 22 that closes may wait for ever for a job of its own: no window, but the application is still there, and does not open again. By now everything is saved, so if it
    is still there after a while the system ends it. No Python is alive by then to do it. (The skin has the same: scripts/ask62.py.)"""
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
