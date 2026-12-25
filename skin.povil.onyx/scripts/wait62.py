# -*- coding: utf-8 -*-
"""A button that opens a window by a script. A small device needs a few seconds until the window is there: pressing again meanwhile must not open a second one on
top of the first, and whoever waits is told that it is coming (once62.py draws the sign). The button writes into d.wait when it was pressed and what it asked for,
and does nothing while something stands there. It is taken away as soon as another window is in front (arrived, in the home's loop), when the script ends (over),
or after twelve seconds by a timer of the skin, whatever has become of the script."""
import sys, time
import xbmcgui
home = xbmcgui.Window(10000)
NOTHING, PAGE, RINGS = 9999, 12003, (10138, 10160)      # no window on top; the page of a film; Kodi's own ring
press = str(home.getProperty('d.wait'))     # '20:15:01 dive.movie'
if press.split(' ')[1:] != ['.'.join(sys.argv[1:])]:
    press = ''                              # somebody else's: a script that Kodi or the skin starts by itself has nothing to do with it


def over():
    """The end of a script: nobody waits for it any more. A press that came after its own belongs to another script."""
    if press and home.getProperty('d.wait') == press:
        home.clearProperty('d.wait')


def arrived(wait, before):
    """before: the press the loop saw last, the window that was in front then, and since when. Another window in front, and the wait is over."""
    if not wait:
        return '', None, 0
    now, window, top = time.monotonic(), xbmcgui.getCurrentWindowId(), xbmcgui.getCurrentWindowDialogId()
    here = window, top
    if wait != before[0]:
        before = wait, None, now
    if top in RINGS or here == before[1] and (top in (NOTHING, PAGE) or now - before[2] < 1):
        return before
    if before[1] is None or here == (before[1][0], NOTHING):        # first seen now; or the one that was still closing has gone, and the new one is yet to come
        return wait, here, now
    home.clearProperty('d.wait')            # (one that has been standing there for a second had come before the loop looked)
    return '', None, 0
