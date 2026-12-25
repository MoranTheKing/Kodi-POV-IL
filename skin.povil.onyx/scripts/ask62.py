# -*- coding: utf-8 -*-
"""Asking Kodi 21 something in a way that cannot bring it down.
Everything a skin or a script has ever asked about stands in one long list inside Kodi. A question that is new makes the list longer, and now and then the
whole list then moves to another place in memory. Kodi 22 locks it. Kodi 21 does not: when it moves while the screen is being drawn, Kodi is gone (it
happened twice in about sixty starts on 25 December 2026; both times a script had just asked something for the first time).
A condition is worked out while the screen stands still, so whatever this script has not asked before is first named in a condition, and only then read.
Every script of the skin that reads anything imports this first; from then on xbmc.getInfoLabel is the function below."""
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
