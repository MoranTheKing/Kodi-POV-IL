"""Otaku's start-up background work waits two minutes (Wizard 0.5.67), and ends when Kodi wants it to (0.5.116).

The owner and many viewers, 5 Dec 2026: Kodi froze right after it started, and opened only after several force-stops.
The log: Otaku's service had just begun its start-up prefetch (the airing calendar: 132 separate requests) when Kodi's
own add-on update began installing a new Otaku; Kodi asked the service to stop, waited on the busy thread
("waiting on thread"), and five seconds later "script didn't stop in 5 seconds - let's kill it" -- then nothing: the
freeze. It comes back with every Otaku update a viewer receives at start.

Kodi checks its repositories as it starts. Otaku's three start-up threads (retrying pending list updates, the
watch-list and the calendar prefetch) now first wait DELAY_S -- in Kodi's own wait, which ends at once when Kodi asks
the service to stop -- so an update at start finds Otaku idle and replaces it at once. After the wait they run as
before. The patch is optional: an Otaku that changed its service file is left as it is and never holds an install up.

28 Dec 2026, seen on Kodi 21.3: that only moved the work. Whoever closed Kodi (or went to another profile) while the
calendar was being fetched stood before the same five seconds and the same kill: 11 s until Kodi was gone instead of 3,
and after two of six kills it never went. Otaku asks its hundred questions through a pool of threads and Kodi waits
for every one of them; a kill can hit the pool's workers between two questions, and then whoever waits for the rest of
the answers waits for good, and Kodi with it.

So once Kodi closes, or wants the service to stop, this work asks nothing more, the lines on which it waits for an
answer are cut, and the work is dropped as a whole. Otaku takes a missing answer for the end of a list and keeps what
came until then as the whole list for a day, and counts every queued update it could not send as a failed try: that is
why Stopped is no Exception. Otaku catches those everywhere, and this has to reach the top.
"""
import os
import threading
import time
import weakref

DELAY_S = 120
LONGEST = 5     # seconds: as long as Kodi waits for a script
_STOP = threading.Event()
_LOCK = threading.Lock()
_DOOR = []                  # Otaku's one door to the network, once it listens
_LINES = weakref.WeakSet()


class Stopped(BaseException):
    """Kodi wants the service to stop: what was being fetched is dropped."""


def _go_on():
    if _STOP.is_set():
        raise Stopped()


def _monitor():
    """Kodi's monitor, and it hears at once that Kodi closes. The word to stop comes only when it is this service's turn:
    until then the hundred questions would hold up all the services before it."""
    import xbmc

    class Ear(xbmc.Monitor):
        def onNotification(self, sender, method, data):
            if method == 'System.OnQuit':
                _STOP.set()
    return Ear()


def later(function, delay=DELAY_S, monitor_factory=None):
    """`function`, run after `delay` seconds unless Kodi asks the service to stop first (then not at all)."""
    make = monitor_factory or _monitor

    def run(*args, **kwargs):
        monitor = make()
        if monitor.waitForAbort(delay) or _STOP.is_set():
            return None
        over = threading.Event()
        try:
            _listen()
            threading.Thread(target=_watch, args=(monitor, make, over), daemon=True).start()
        except Exception:       # another Otaku: nothing was touched, its work runs as it did before
            pass
        try:
            return function(*args, **kwargs)
        except Stopped:
            return None
        finally:
            over.set()
    run.__name__ = getattr(function, '__name__', 'later')
    run.__wrapped__ = function
    return run


def _watch(monitor, make, over):
    """As long as the work lasts: hears that Kodi wants it to end, and cuts the lines on which it waits for an answer.
    A thread is told Kodi's news only by a monitor of its own, and only while it waits in it."""
    import socket
    ear = make()
    while not over.is_set() and not _STOP.is_set():
        if ear.waitForAbort(0.2) or monitor.abortRequested():
            _STOP.set()
    until = time.time() + LONGEST
    while not over.is_set() and time.time() < until:
        with _LOCK:
            lines = list(_LINES)
        for line in lines:
            try:
                # (not SSLSocket's own shutdown: it takes the encryption away first, and a question on its way would go out open)
                socket.socket.shutdown(line, socket.SHUT_RDWR)
            except OSError:
                pass            # it has ended by itself, or is not through yet
            if os.name == 'nt':
                # Windows lets whoever waits for this line sleep on until it is closed in earnest
                try:
                    super(socket.socket, line).close()
                except OSError:
                    pass
        over.wait(0.1)


def _listen():
    """Once in the service, whose Python is its own: every question of Otaku's goes through this one door."""
    with _LOCK:
        if _DOOR:
            return
        import socket
        import ssl
        from resources.lib.ui import client
        request = client.request

        def request_unless_stopping(*args, **kwargs):
            _go_on()
            answer = request(*args, **kwargs)
            _go_on()            # (a line that was cut comes back as "nothing", like the end of a list)
            return answer

        def remembered(begin):
            def begin_and_be_remembered(line, *args, **kwargs):
                with _LOCK:
                    _LINES.add(line)
                return begin(line, *args, **kwargs)
            return begin_and_be_remembered
        socket.socket.connect = remembered(socket.socket.connect)
        ssl.SSLSocket.do_handshake = remembered(ssl.SSLSocket.do_handshake)     # (its line is a new one)
        client.request = request_unless_stopping
        _DOOR.append(client)
