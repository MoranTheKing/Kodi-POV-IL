# MoranSubs by MoranTheKing - https://github.com/MoranTheKing/Kodi-POV-IL
# SPDX-License-Identifier: GPL-3.0-or-later (additional terms: LICENSE.txt)
"""Kodi closes, or stops this add-on: whoever of ours still waits for an answer is let go (0.3.139).

Kodi waits for every thread of a script before it closes, and a thread that waits for the network hears nothing until
the answer comes or its time is over: 45-90 s for a translation, up to 15 minutes for the proofread. After 5 s Kodi
ends the script by force. That does not wake the thread either, and it can hit the one the others wait for. QA Kodi
21.3, 30 Dec 2026: closed while a translation picked by hand was on its way, it stood there for 42 s; while an automatic
one was, it did not close at all. Without a translation it takes 4 s. (Otaku had the same: otaku_quiet_start.py in the
Wizard, whose way this is.)

So somebody listens beside every run of ours. At the word our own waits end (wait(), now()), and after a second for what
is nearly done the lines on which somebody still waits are cut. Whoever waited on one, or wants to open a new one, is
ended the way Kodi ends a script, only at once: SystemExit. An ordinary error would be tried again, or written down as
"nothing was found".

`xbmc.Monitor().abortRequested()`, asked at the moment one wants to know, always says no: a monitor made after the word
was given never hears it. now() is the one to ask.
"""

import os
import sys
import threading
import time
import weakref

TURN = 0.1          # seconds between two looks
GRACE = 1.0         # for an answer that is nearly there, an upload that is nearly done
LONGEST = 20.0      # (Kodi's patience with a script is 5 s, but this one's turn may come after others')
EAR = 'MoranSubsClosing'

_word = threading.Event()
_lock = threading.Lock()
_lines = weakref.WeakSet()
_gone = weakref.WeakSet()       # the ones that were cut


def now():
    """Whether Kodi closes, or stops this add-on."""
    return _word.is_set()


def wait(seconds):
    """time.sleep() that ends when Kodi closes. True: it does."""
    return _word.wait(max(0.0, seconds))


def _ear():
    import xbmc

    class Ear(xbmc.Monitor):
        def onNotification(self, sender, method, data):
            # Kodi stops one script after the other: this comes at once, the word to stop only when it is our turn
            if method == 'System.OnQuit':
                _word.set()
    return Ear()


def _ends_with_the_line(owner, name):
    """On a line that was cut `name` ends the run: an error would be tried again, or believed."""
    real = getattr(owner, name)
    if getattr(real, 'known_to_closing', False):
        return

    def step(line, *args, **kwargs):
        try:
            return real(line, *args, **kwargs)
        finally:
            if getattr(line, '_sock', line) in _gone:
                raise SystemExit
    step.known_to_closing = True
    setattr(owner, name, step)


def _know_the_lines():
    """From here on every line this script opens is known. (Its Python is its own: no other add-on's lines.)"""
    import socket
    begin = socket.socket.__init__
    if getattr(begin, 'known_to_closing', False):
        return

    def __init__(line, *args, **kwargs):
        if _word.is_set():
            raise SystemExit
        locked = getattr(sys.modules.get('ssl'), 'SSLSocket', None)
        if locked:                          # (not loaded for its own sake: many a run never opens a line)
            _ends_with_the_line(locked, 'do_handshake')
        begin(line, *args, **kwargs)
        with _lock:
            _lines.add(line)
    __init__.known_to_closing = True
    socket.socket.__init__ = __init__       # (an encrypted line is one of these too, made from the open one)
    _ends_with_the_line(socket.socket, 'connect')
    _ends_with_the_line(socket.SocketIO, 'readinto')        # (every answer over http is read through it)


def _cut():
    import socket
    with _lock:
        lines = list(_lines)
    for line in lines:
        _gone.add(line)
        try:
            # (not SSLSocket's own shutdown: it takes the encryption away first, and a question on its way would go out open)
            socket.socket.shutdown(line, socket.SHUT_RDWR)
        except OSError:
            pass                # it has ended by itself
        if os.name == 'nt':
            # Windows lets whoever waits for this line sleep on until it is closed in earnest
            try:
                super(socket.socket, line).close()
            except OSError:
                pass


class watch:
    """`with watch():` a run of ours, and beside it somebody who hears that Kodi closes."""

    def __enter__(self):
        self._over = threading.Event()
        _word.clear()
        try:
            _know_the_lines()
            listener = threading.Thread(target=self._listen, name=EAR)
            listener.daemon = True
            listener.start()
        except Exception:
            pass                # without it the run goes as it always did
        return self

    def __exit__(self, *_error):
        self._over.set()
        return False

    def _done(self):
        """The run is over, and so is every thread it left behind."""
        if not self._over.is_set():
            return False
        not_ours = (threading._MainThread, threading._DummyThread)
        return not any(t.is_alive() for t in threading.enumerate() if t.name != EAR and not isinstance(t, not_ours))

    def _listen(self):
        try:
            ear = _ear()        # made here: a monitor is told Kodi's news only in the thread that made it, while that waits in it
        except Exception:
            return
        while not _word.is_set():
            if self._done():
                return
            if ear.waitForAbort(TURN):
                _word.set()
        since = time.monotonic()
        while not self._done() and time.monotonic() - since < LONGEST:
            if time.monotonic() - since >= GRACE:
                _cut()
            time.sleep(TURN)
