"""One episode at a time: taps that piled up while Kodi was busy.

Right after Kodi starts (a dozen add-on services loading), POV can take
several seconds to begin handling a tap on an episode. People tap again --
and once Kodi frees up, every queued tap opens its own source search and
playback, one after another (field video and logs, Oct 2026: four episodes
started back to back).

From POV's router.py, before POV is imported: a play request that arrives
while another one is still finding sources -- started less than a minute ago
and nothing playing yet -- is dropped. Anything while a video plays (POV's
own next-episode playback) and any request after the first one finished or
was cancelled goes through as before. The Wizard's profile service clears
the mark as soon as a video plays (POV's request stays alive for the whole
playback, and a tap right after stopping a bad source is a new choice).

The trailer behind the posters is not such a video (film_plays). Trailers are
on for everyone since Nov 2026, so at the home and in a list something plays
nearly all the time, and until 0.5.103 that counted as a film: the mark was
wiped within half a second, no notice showed, and in a list (all movies, a
search, a season) a second tap opened a second search and a second source
list over the first (QA Kodi, 23 Dec 2026, a box's slowness imitated; over a
home poster Kodi's own spinner takes the second tap).

A request is over when POV's route returns (router.py, after Router()()), not
when its interpreter exits: that one can stay alive for a while afterwards,
waiting on POV's scraper threads. Until 0.5.49 the mark waited for the exit,
so a title picked right after closing another one's source list was dropped
as a queued tap -- and the toast spoke of an "episode" on a movie (a viewer,
Nov 2026, a video: two movies in a row, nothing played).

When Kodi is busy (the first seconds after it starts, on a slow box several
seconds), nothing showed between the tap and POV's sources window, so people
tapped again. A notice says the episode is being looked up as soon as the
request arrives (0.4.61 waited 1.5 s first -- still a gap on a Shield, field
video Oct 2026), and it is closed the moment POV's own window is up.
"""
import time

PROPERTY = 'povil.play.started'
PLAY_MODES = ('play_media',)
WINDOW_S = 60.0
NOTICE_S = 8.0          # the notice's longest life; closed earlier by the watcher
DROPPED_S = 2.5         # ... and the shortest of the one a dropped tap gets
# Kodi keeps a newer notice back until the one on the screen has had its second. One still kept back when POV's
# window opens would come up over it, with nobody left to take it down: a tap this soon after the pick gets none.
FRESH_S = 1.5
TOLD = 'povil.play.told'        # the pick a dropped tap was told about already
NOTICE_STEP_S = 0.1
# POV's own progress (full screen or background bar) or its results list.
POV_WINDOWS = ('Window.IsVisible(progress_media.xml) | Window.IsVisible(sources_results.xml)'
               ' | Window.IsActive(extendedprogressdialog)')
# The trailer behind the posters, told by its address: the one its desk names while the player has it
# (trailers.FILE), and the last one it named -- the desk empties the property a moment BEFORE the player has
# stopped, just as POV's window opens, and in that moment the trailer must not pass for the film.
TRAILER = 'povil.tr.file'
LAST_TRAILER = 'povil.tr.last'
# The mark this interpreter set last. With POV's "fast navigation" the
# interpreter is reused and never exits between requests: a new request here
# means the previous one is over.
_LAST = [None]
# Marks of requests whose POV route returned (router.py, after Router()()):
# atexit runs only after the notice timer, and never with fast navigation.
_OVER = set()


def _mode(argv):
    query = (argv[2] if len(argv) > 2 else '').lstrip('?')
    for part in query.split('&'):
        name, _, value = part.partition('=')
        if name == 'mode':
            return value
    return ''


def film_plays(win, player):
    """Is something playing that is not the trailer behind the posters? (The profile service asks every half second,
    so the last trailer is always remembered.)"""
    trailer = win.getProperty(TRAILER)
    if not trailer:
        trailer = win.getProperty(LAST_TRAILER)
    elif trailer != win.getProperty(LAST_TRAILER):
        win.setProperty(LAST_TRAILER, trailer)
    if not player.isPlaying():
        return False
    try:
        return not trailer or player.getPlayingFile() != trailer
    except Exception:
        return player.isPlaying()       # (it ended between the two questions)


def duplicate(argv):
    """True when this request should be dropped (the caller exits)."""
    try:
        if _mode(argv) not in PLAY_MODES:
            return False
        import xbmc
        import xbmcgui
        win = xbmcgui.Window(10000)
        if _LAST[0] is not None:
            _finished(_LAST[0])
            _LAST[0] = None
        now = time.time()
        try:
            started = float(win.getProperty(PROPERTY) or 0)
        except ValueError:
            started = 0.0
        if 0 <= now - started < WINDOW_S and not film_plays(win, xbmc.Player()):
            xbmc.log('[POV IL] play request dropped: the previous pick is still looking for sources',
                     xbmc.LOGINFO)
            try:
                _dropped_notice(win, started, now)
            except Exception:
                pass
            return True
        win.setProperty(PROPERTY, repr(now))
        _LAST[0] = now
        import atexit
        atexit.register(_finished, now)
        _searching_notice(now)
        return False
    except Exception:
        return False


def _dropped_notice(win, started, now):
    """Say why the tap did nothing. A movie or an episode: the words fit both. They take the first notice's place on
    the screen, so they stay as long as that one would have -- gone earlier, a slow box showed nothing again until the
    sources did -- and the first pick's watcher takes them down with POV's window. Once for a pick: they are still
    there at the next tap."""
    import xbmc
    import xbmcgui
    seconds = DROPPED_S
    if now - started < NOTICE_S and not xbmc.getCondVisibility(POV_WINDOWS):
        if now - started < FRESH_S or win.getProperty(TOLD) == repr(started):
            return
        win.setProperty(TOLD, repr(started))
        seconds = max(DROPPED_S, NOTICE_S - (now - started))
    xbmcgui.Dialog().notification('POV IL', 'הבחירה הקודמת עדיין מחפשת מקורות...',
                                  time=int(seconds * 1000), sound=False)


def _searching_notice(started):
    """Say the tap counted, now; take the notice down once POV shows its own
    window, plays, or the request is over."""
    try:
        import xbmc
        import xbmcgui
        if film_plays(xbmcgui.Window(10000), xbmc.Player()):
            return          # POV's next episode during playback: no notice
        xbmcgui.Dialog().notification('POV IL', 'מחפש מקורות...',
                                      time=int(NOTICE_S * 1000), sound=False)
        import threading
        threading.Thread(target=_watch_notice, args=(started,)).start()
    except Exception:
        pass


def _watch_notice(started):
    """Close the notice once POV's own window is up or a film plays (any toast
    then on screen is ours or the guard's). A request that ended without a
    window -- POV's "no results" / "no debrid" toast comes next -- only stops
    the watch; within its first second Kodi still shows our notice, so it can
    be closed safely then."""
    try:
        import xbmc
        import xbmcgui
        monitor, player, win = xbmc.Monitor(), xbmc.Player(), xbmcgui.Window(10000)
        shown = time.time()
        waited = 0.0
        while waited < NOTICE_S:
            over = (started in _OVER or _LAST[0] != started
                    or win.getProperty(PROPERTY) != repr(started))
            up = not over and (film_plays(win, player) or xbmc.getCondVisibility(POV_WINDOWS))
            if over or up:
                if ((up or time.time() - shown < 0.8)
                        and xbmc.getCondVisibility('Window.IsVisible(notification)')):
                    xbmc.executebuiltin('Dialog.Close(notification,true)')
                return
            if monitor.waitForAbort(NOTICE_STEP_S):
                return
            waited += NOTICE_STEP_S
    except Exception:
        pass


def request_over():
    """POV's route returned (no results, cancelled, or playback over): the
    notice timer stops, and the next tap is a new choice now -- the
    interpreter may still wait on POV's threads before atexit runs."""
    if _LAST[0] is not None:
        _OVER.add(_LAST[0])
        _finished(_LAST[0])


def _finished(started):
    """This request is over (playing, cancelled or failed): the next tap is a
    new choice, not a queued one."""
    try:
        import xbmcgui
        win = xbmcgui.Window(10000)
        if win.getProperty(PROPERTY) == repr(started):
            win.clearProperty(PROPERTY)
    except Exception:
        pass
