# -*- coding: utf-8 -*-
"""Bringing the skin back after its files were swapped (Windows, modular_updater._swap_loaded_skin).

Up to Kodi 21 ReloadSkin() loads the skin that UnloadSkin() has put away. Kodi 22 forgets a skin it has unloaded, so its
ReloadSkin() has nothing to reload and the screen stays black until Kodi is closed (22.0-RC2, 25 Dec 2026: Onyx 4.0.0
arriving on a Windows computer). It has LoadSkin(id) for that, a command Kodi 21 does not know.
"""
import os

import xbmc


def windows():
    """Only there a skin is ever unloaded for its update."""
    return os.name == 'nt'


def forgets():
    """Is this a Kodi that forgets a skin it has unloaded?"""
    try:
        return int(xbmc.getInfoLabel('System.BuildVersion').split('.')[0]) > 21
    except ValueError:
        return False


def load(skin):
    xbmc.executebuiltin('LoadSkin({0})'.format(skin) if forgets() else 'ReloadSkin()')


def bring_back(log=None):
    """No skin on the screen after the update pass: an older Wizard has left it so.

    When the Wizard and the skin are updated in the same start, the Wizard that was there before (0.5.104 or older) goes
    on running until Kodi is closed, and all it knows is ReloadSkin(). What it reads from the disk after the pass is this
    version already: addon_origins.repair() is the first of that, and calls this. Returns whether a skin was loaded.
    """
    if not (windows() and forgets()):
        return False
    monitor = xbmc.Monitor()
    for pause in (0.5, 0.5, 0):         # three looks: a skin that is just being loaded has no shape either
        if xbmc.getInfoLabel('Skin.AspectRatio') or (pause and monitor.waitForAbort(pause)):
            return False
    if log:
        log('[LoadedSkin] no skin on the screen after the updates: loading {0}'.format(xbmc.getSkinDir()))
    load(xbmc.getSkinDir())
    return True
