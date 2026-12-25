# -*- coding: utf-8 -*-
"""Asking Kodi 21 for a label in a way that cannot bring it down.

Everything a skin or a script has ever asked about stands in one long list inside Kodi (GUIInfoManager's m_multiInfo). A
question that is new makes the list longer, and now and then the whole list moves to another place in memory. Kodi 22 locks
it; Kodi 21 does not: when it moves while the screen is being drawn, Kodi is gone without a word in its log. On 25 Dec 2026
a script that did nothing but ask new questions brought Kodi 21.3 down in 6 of 8 runs, and Kodi 22 in none.

A condition is worked out while the screen stands still, so whatever has not been asked before is first named in a
condition, and only then read: none of 7 runs came down. default.py and service.py load this before anything else of
MoranSubs; from then on xbmc.getInfoLabel is the function below, in this script only. (The Wizard has the same file.)
"""
import re

import xbmc

_ask, _known = xbmc.getInfoLabel, set()
_PART = re.compile(r'\$(?:ESC)?INFO\[([^\],\[]+)')


def label(question):
    new = [part for part in dict.fromkeys(_PART.findall(question) if '$' in question else [question])
           if part and part not in _known]
    if new:
        xbmc.getCondVisibility(' | '.join('String.IsEmpty(%s)' % part for part in new))
        _known.update(new)
    return _ask(question)


if getattr(_ask, '__name__', '') != 'label':        # (a second import of this file under another name)
    xbmc.getInfoLabel = label
