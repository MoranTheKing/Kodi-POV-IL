"""POV's sync service hears that Kodi closes (Wizard 0.5.124).

It waits with its questions to Trakt, MDBList and TMDb while something plays, while a list is being filled and while a
screen saver is on: `while (player.isPlaying() or ...): monitor.waitForAbort(10)`. That loop never asks whether Kodi
closes. From that moment on every wait ends at once, so with one of the three still true the loop runs without a pause
and without an end. Kodi waits five seconds for the service, kills it, and then stands: no window, but the application is
still there and does not open again. Seen on a Kodi 22 that was closed while a trailer began (31 Dec 2026); brought about
in Kodi 21 (it stood until it was ended by hand) and in the Kodi 22 app (ended by our net after 15 seconds).

The player is the first thing the loop asks. This one ends the service's thread there once Kodi closes.
"""


class Player:
    def __init__(self, player, monitor):
        self._player, self._monitor = player, monitor

    def isPlaying(self):
        if self._monitor.abortRequested():
            raise SystemExit        # (of this thread only: threading takes it for an ordinary end)
        return self._player.isPlaying()

    def __getattr__(self, name):
        return getattr(self._player, name)
