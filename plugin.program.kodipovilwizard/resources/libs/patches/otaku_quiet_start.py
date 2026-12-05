"""Otaku's start-up background work waits two minutes (Wizard 0.5.67, Dec 2026).

The owner and many viewers, 5 Dec 2026: Kodi froze right after it started, and opened only after several force-stops.
The log: Otaku's service had just begun its start-up prefetch (the airing calendar: 132 separate requests) when Kodi's
own add-on update began installing a new Otaku; Kodi asked the service to stop, waited on the busy thread
("waiting on thread"), and five seconds later "script didn't stop in 5 seconds - let's kill it" -- then nothing: the
freeze. It comes back with every Otaku update a viewer receives at start.

Kodi checks its repositories as it starts. Otaku's three start-up threads (retrying pending list updates, the
watch-list and the calendar prefetch) now first wait DELAY_S -- in Kodi's own wait, which ends at once when Kodi asks
the service to stop -- so an update at start finds Otaku idle and replaces it at once. After the wait they run as
before. The patch is optional: an Otaku that changed its service file is left as it is and never holds an install up.
"""
DELAY_S = 120


def later(function, delay=DELAY_S, monitor_factory=None):
    """`function`, run after `delay` seconds unless Kodi asks the service to stop first (then not at all)."""
    def run(*args, **kwargs):
        if monitor_factory is None:
            import xbmc
            monitor = xbmc.Monitor()
        else:
            monitor = monitor_factory()
        if monitor.waitForAbort(delay):
            return None
        return function(*args, **kwargs)
    run.__name__ = getattr(function, '__name__', 'later')
    run.__wrapped__ = function
    return run
