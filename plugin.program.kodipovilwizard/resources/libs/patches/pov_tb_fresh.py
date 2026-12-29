# Kodi POV IL by MoranTheKing - https://github.com/MoranTheKing/Kodi-POV-IL
# SPDX-License-Identifier: GPL-3.0-or-later (additional terms: LICENSE.txt)
"""POV: the files of something that was put into the viewer's TorBox a moment ago (30 Dec 2026).

To play a source POV adds it to the account and asks at once which files it holds. TorBox answers out of a copy of the
account that can be a few moments old: in 6 of 30 such questions it did not know what it had just taken, and said so with
"success" and an empty answer ("No torrents found for this user."). POV read that as a source without files, threw it out
and went on to the next one: a list full of sources, and nothing plays. Past the copy (bypass_cache) the files stand there
at once or, now and then, half a second later. (Umbrella had the same fault until its own 6.8.05.)"""
import time

import xbmc

PAUSE = 0.5         # seconds between two questions
LONGEST = 6.0       # after that many seconds the source is given up, as before
SHORT = 1.5         # ... and the ones after it in the same minute wait no longer than this: TorBox itself is out of order then
gave_up = [None]    # when a source was given up last (a clock that nobody sets: a streamer's own jumps when the network comes)


def info(api, path, ident, longest=LONGEST):
    """TorBox's answer about one item, asked again while it knows no files of it."""
    began, asked, source = time.monotonic(), 0, longest >= LONGEST       # (a folder of the cloud may really be empty)
    if gave_up[0] is not None and 0 <= began - gave_up[0] < 60:
        longest = min(longest, SHORT)
    while True:
        answer = api.api('get', path, params={'id': ident, 'bypass_cache': 'true'})
        asked += 1
        if not isinstance(answer, dict) or answer.get('files'):
            break                                       # (no dict: the network failed, and POV has said so)
        if time.monotonic() - began + PAUSE > longest or xbmc.Monitor().waitForAbort(PAUSE):
            break
    if isinstance(answer, dict):
        known = bool(answer.get('files'))
        if source:
            gave_up[0] = None if known else time.monotonic()
        if asked > 1:
            xbmc.log(('KODI_POV_IL torbox knew the files of a new item after {0} questions, {1:.1f} s' if known else
                      'KODI_POV_IL torbox still knows no files of a new item after {0} questions, {1:.1f} s').format(
                          asked, time.monotonic() - began), xbmc.LOGINFO)
    return answer
