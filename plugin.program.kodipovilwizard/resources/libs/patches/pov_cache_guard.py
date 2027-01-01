"""Keep POV's search results when its results cache cannot be written.

POV's ExternalSource.get_movie_source / get_episode_source write a provider's
results to providerscache.db (ExternalProvidersCache.set) BEFORE adding them
to the list. When that write raises -- "database disk image is malformed"
after the disk filled up, or the disk still full -- results()'s bare
`except: pass` swallows it and the provider returns nothing. The progress
counters have already climbed, so the search looks like it found thousands
and then shows "No Results", with nothing in the log.

Field report (24 Oct 2026, LG webOS TV, POV 6.10.22): over 2,000 results
counted, "No Results" shown; providerscache.db was malformed since the disk
filled. guard() makes a failed cache write cost only the cache: the results
are kept and the failure is logged once.

And "this provider has nothing" is not remembered for long (Wizard 0.5.132).
A provider that could not be reached for a moment answers like one that has
nothing: an empty list. POV keeps that answer as long as a full one, and since
6.13.01 that is 30 days for a film that came out more than 90 days ago (it was
4 hours), so one bad minute on the line would leave a film without sources for
a month. An empty answer is asked again after 4 hours, as films always were.
Nor is the list of a film of this year or the last one: its date is the day it
came to the cinemas, and the good copy often comes more than 90 days later. It
is asked again after a day.
"""
import time

import xbmc

_logged = []
NOTHING, NEW_FILM = 4, 24       # hours


def _hours(mediatype, year, results, hours):
    if not isinstance(hours, (int, float)):
        return hours
    if not results:
        return min(hours, NOTHING)
    if mediatype == 'movie' and str(year).isdigit() and int(year) >= time.localtime().tm_year - 1:
        return min(hours, NEW_FILM)
    return hours


def guard(cls):
    original = getattr(cls, 'set', None)
    if original is None or getattr(original, '_povil_guarded', False):
        return

    def set(self, *args, **kwargs):
        # (source, mediatype, tmdb_id, title, year, season, episode, results, expire_time)
        if len(args) == 9:
            args = args[:8] + (_hours(args[1], args[4], args[7], args[8]),)
        try:
            return original(self, *args, **kwargs)
        except Exception as exc:
            if not _logged:
                _logged.append(True)
                xbmc.log('[POV IL] results cache write failed ({0}: {1}); '
                         'the results are kept'.format(type(exc).__name__, exc),
                         xbmc.LOGWARNING)
            return None

    set._povil_guarded = True
    cls.set = set
