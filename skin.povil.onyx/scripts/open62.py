# -*- coding: utf-8 -*-
"""The opening: the sign stays until the first row is there (never long), and then the home screen comes out of it."""
import time
import xbmc, xbmcgui, xbmcvfs
RING = 'special://skin/sounds/onyx/open.wav'
home, mon, vis = xbmcgui.Window(10000), xbmc.Monitor(), xbmc.getCondVisibility
ROWS = [str(r) for a, b in ((5011, 5018), (5021, 5028), (5031, 5034), (5041, 5044), (5051, 5057), (5061, 5069), (5091, 5100), (5101, 5104)) for r in range(a, b)]


def main():
    if home.getProperty('inf.seen') or home.getProperty('inf.opening'):
        return
    home.setProperty('inf.opening', '1')
    start, full = time.monotonic(), 0
    least, most = (1.0, 5.0) if vis('Skin.HasSetting(Onyx2LowMotion)') else (2.3, 6.0)
    while time.monotonic() - start < most and not mon.waitForAbort(.1):
        # nothing is waited for in a child's room, nor on a tab without rows
        ready = vis('Skin.HasSetting(POVILChild)') or home.getProperty('povil.tab') in ('search', 'settings') or any(vis('Integer.IsGreater(Container(%s).NumItems,0)' % r) for r in ROWS)
        full = full + 1 if ready else 0
        if full >= 3 and time.monotonic() - start >= least:
            break
    home.setProperty('inf.seen', '1')
    if xbmcvfs.exists(RING) and not vis('Skin.HasSetting(Onyx5Quiet) | Skin.HasSetting(Night5)'):
        xbmc.playSFX(RING)


main()
