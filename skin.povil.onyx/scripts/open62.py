# -*- coding: utf-8 -*-
"""The sound of the opening (Timers.xml, povil_open: the sign has stood until the first row was there, and the home screen comes out of it)."""
import xbmc, xbmcvfs
RING = 'special://skin/sounds/onyx/open.wav'
if xbmcvfs.exists(RING):
    xbmc.playSFX(RING)
