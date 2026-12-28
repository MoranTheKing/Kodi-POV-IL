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


def now():
    """Kodi itself is closing; it is not just this service that has to stop. From that word on its main thread answers nobody any more, at once
    (seen on 21 and 22). To be asked only after "stop" was heard: whoever asks before it waits for a Kodi that may be busy."""
    try:
        said = xbmc.executeJSONRPC('{"jsonrpc":"2.0","id":1,"method":"XBMC.GetInfoBooleans","params":{"booleans":["true"]}}')
        return '"result"' in said and '"true"' not in said
    except (AttributeError, TypeError):
        return False


def make_sure():
    """This service has heard that it has to stop."""
    if xbmcvfs.exists(MARK) is True and now():
        close_for_sure()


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
