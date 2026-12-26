"""A film goes on from the same minute when its source is changed (Wizard 0.5.108).

A viewer, 26 Dec 2026: "if I change the source the film starts from the beginning and not from the point where I stopped".
The player's button asked POV (or Umbrella) for the sources of the title that plays and said nothing about the place. POV
keeps a place only from 5% of a film on (six minutes of a two-hour one), and what it asks about is the place it kept last:
up to a minute old, and with Trakt the one from before this play. So whoever changed a source in the first minutes, which
is when most of them are changed, began again.

Now the request itself says where the film stood (povil_at seconds of povil_of), and whatever is picked from the list it
opens starts there, with no question asked. It is said in the request and kept nowhere: the same title picked from another
list, or tomorrow, is played as always.
- POV: pov_episode_order.no_resume (check_bookmarks asks nothing) and pov_double_episode.begin (it opens there).
- Umbrella: umbrella_double_episode.stamp (it asks nothing) and started (its own going-on seeks to this place).
The place is told in seconds, and a few seconds before it are shown again. Another copy of the same film is a little longer
or shorter at its ends and has the same moment at the same second, unless it runs at the speed of a European disc (4% faster):
within() says where it is once the new file's length is known.
An episode that the files hold as two parts (pov_episode_order): the request names the part that plays, and the place is that
part's alone -- POV plays the next part in the same process, with this very request in its hands.
"""
import json
import sys
from urllib.parse import parse_qsl

AT, OF = 'povil_at', 'povil_of'     # in the request: the place and the length, in seconds
PART = 'povil_part'                 # pov_episode_order.PART_PARAM: the part of a merged episode
WINDOW = 'povil.play.window'        # pov_double_episode.PROPERTY: the part of a file with several episodes that plays
BACK = 8.0                          # seconds that are shown again
LEAST = 45.0                        # nearer to the beginning than this there is no place to go back to
REST = 60.0                         # ... nor this close to the end
LAST = .95                          # of the length: no copy that is a little shorter ends before that
SPEED = (.03, .055)                 # so much longer or shorter: the same pictures at 25 a second instead of 24
NEAR = (4.0, 20.0)                  # seconds before and after the place that count as being there (it plays already)


def _number(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def here(tmdb, season=None, episode=None):
    """What to add to the request for other sources of the title that plays: {povil_at, povil_of}, or nothing."""
    try:
        import xbmc
        player = xbmc.Player()
        at, of = float(player.getTime()), float(player.getTotalTime())
        part = _part(tmdb, season, episode)
        if part:                    # (a file of two episodes: the place inside the one that was asked for)
            at, of = at - part[0], part[1] - part[0]
        if not LEAST <= at <= of - REST:
            return {}
        return {AT: '%d' % at, OF: '%d' % of}
    except Exception:
        return {}


def _part(tmdb, season, episode):
    """(start, end) of the episode in a file that holds several (pov_double_episode), or None for a file of its own."""
    if _number(episode) is None:
        return None
    import xbmcgui
    text = xbmcgui.Window(10000).getProperty(WINDOW)
    said = json.loads(text) if text else {}
    if (str(said.get('tmdb')), _number(said.get('season')), _number(said.get('episode'))) != (
            str(tmdb), _number(season), _number(episode)):
        return None
    return float(said['start']), float(said['end'])         # (not known yet, in the first seconds: no place)


def asked(tmdb, season=None, episode=None, part=None):
    """(seconds, of how many) where a play begins, when it was picked for "change source" of this very title; None for
    every other play. ``part``: "2/3" (POV's meta), of an episode that the files hold as parts."""
    try:
        said = dict(parse_qsl(sys.argv[2].lstrip('?')))
        if AT not in said or (said.get('tmdb_id') or said.get('tmdb'), _number(said.get('season')),
                              _number(said.get('episode'))) != (str(tmdb), _number(season), _number(episode)):
            return None
        if part and _number(str(part).split('/')[0]) != _number(said.get(PART)):
            return None                 # (the part after it)
        at, of = float(said[AT]), float(said[OF])
        return (max(0.0, min(at - BACK, of * LAST)), of) if 0 < at < of else None
    except Exception:
        return None


def percent(place):
    """The same place in percent, as POV and Umbrella keep theirs."""
    return round(100.0 * place[0] / place[1], 3)


def within(place, total):
    """The second of that moment in a copy of ``total`` seconds."""
    at, of = place
    ratio = total / of
    if SPEED[0] <= abs(ratio - 1.0) <= SPEED[1] or at > total - REST:
        return at * ratio
    return at


def go_on(player, place, total):
    """The film plays: is it at the place? (Kodi went there by itself, or did not take the seconds, or this copy runs at
    another speed.) At most one jump, and only when it is some way off."""
    target = within(place, total)
    now = float(player.getTime())
    if target - NEAR[0] <= now <= target + NEAR[1]:
        return None
    player.seekTime(target)
    return target
