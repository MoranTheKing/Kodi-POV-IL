"""The rows of the home are asked again.

Kodi's own way is a library scan of a folder that does not exist: when it says "scanned", every list asks again. But the
home answers every word of the library by letting go of all its pictures whose names can change (GUIWindowHome.cpp sends
GUI_MSG_REFRESH_THUMBS, GUIImage.cpp frees them at once; 21.3 and 22 alike). In Onyx that is the whole stage: figures,
world and name were gone for 65 ms on a PC and for 0.7 s on one slowed down to a weak streamer (29 Dec 2026), at every
start and after every new rating.

The addresses of Onyx's rows therefore carry one word more, povil_t=<WORD>. A new time stands there, Kodi sees another
address and asks that row again, and no picture moves. The home says that its rows know the word (KNOWS, Home.xml);
where it does not, Kodi's own way it is, as before.

It runs in the Wizard's service and inside POV: nothing is imported from the Wizard here.
"""
import time

SKIN = 'skin.povil.onyx'
KNOWS = 'povil.rows.word'
WORD = 'povil.rows.t'
TOKEN = '$INFO[Window(home).Property(%s)]' % WORD       # as it stands in the skin's addresses
# (the third word: no scan window -- it stopped a trailer over the home, Wizard 0.5.41)
KODIS_WAY = 'UpdateLibrary(video,special://skin/foo,false)'


def ask(xbmc, home):
    """home: Kodi's window 10000; or None for rows that carry no word, those of other add-ons (Idan Plus).
    Says which way it went."""
    try:
        if home is not None and home.getProperty(KNOWS) and xbmc.getSkinDir() == SKIN:
            home.setProperty(WORD, repr(time.time()))
            return 'word'
    except Exception:
        pass
    xbmc.executebuiltin(KODIS_WAY)
    return 'library'
