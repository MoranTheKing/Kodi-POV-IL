# MoranSubs by MoranTheKing - https://github.com/MoranTheKing/Kodi-POV-IL
# SPDX-License-Identifier: GPL-3.0-or-later (additional terms: LICENSE.txt)
"""Subtitles for an episode that plays from a file holding two (or three) episodes (MoranSubs 0.3.120).

A viewer, Dec 2026, Strike Back season 1: "episode 1 held 2 as well ... the subtitles were not good". Its Blu-ray
releases name their files S01E01-E02 / S01E01E02. Wizard 0.5.77 plays episode 2 of such a file from its own part and
publishes the file's episodes and parts (Window(10000).Property(povil.play.window); Wizard 0.5.78 adds every part and
a "pending" mark before the file's length is known):

    {"tmdb": "32573", "season": 1, "first": 1, "last": 2, "episode": 2,
     "start": 2700.0, "end": 5400.0, "total": 5400.0, "parts": [[0.0, 2700.0], [2700.0, 5400.0]], "cut": "split"}

What this module gives the rest of MoranSubs:
- playing(info): the file's episodes, when what plays is such a file (the Wizard's mark for this title, season and
  episode; else the playing release's own name);
- fits(name, d): a subtitle made for that same file ("Strike.Back.S01E01-E02.720p.BluRay") -- timed to the whole file,
  delivered as it is. Wizdom lists those under the file's first episode only (E01, E03, E05), so the search of a
  later episode adds the first's;
- conflicts(name, season, episode, d): the episode guards' answer for such a file (S01E01-E02 is not "another
  episode" while episode 2 plays from it);
- place(text, seconds) / join(pieces): a single episode's subtitle put at its part of the file, the file's episodes
  joined into one subtitle.
Nothing here reads or logs a link.
"""
import json
import re
import time

PROPERTY = 'povil.play.window'

# The same reading of a name as the Wizard's (patches/pov_double_episode.py span(); a test keeps them equal):
# lower-case, every run of other characters one '.', keeping '-', '&' and '+' (they join a range).
_SEP = re.compile(r'[^a-z0-9\-&+]+')
_START = re.compile(r'(?<![a-z0-9])s0*(\d{1,2})\.?e0*(\d{1,3})(?![0-9])|(?<![a-z0-9])0*(\d{1,2})x0*(\d{1,3})(?![0-9])')
_NEXT_E = re.compile(r'[.\-&+]*(?:(?:and|to|y|et)\.)?(?:s0*(\d{1,2})\.?)?e0*(\d{1,3})(?![0-9])')
_NEXT_X = re.compile(r'[.\-&+]*(?:(?:and|to|y|et)\.)?0*(\d{1,2})x0*(\d{1,3})(?![0-9])')
_NEXT_RANGE = re.compile(r'-0*(\d{1,3})(?![a-z0-9])')


def episodes(name, season):
    """(first, last) of `season` that a name says it holds -- one episode (first == last) or a run of them; None when
    it names no episode of that season."""
    try:
        season = int(season)
        text = _SEP.sub('.', str(name or '').lower())
    except Exception:
        return None
    m = _START.search(text)
    if not m:
        return None
    x_form = m.group(1) is None
    s, e = (m.group(3), m.group(4)) if x_form else (m.group(1), m.group(2))
    if int(s) != season:
        return None
    first = last = int(e)
    pos = m.end()
    while True:
        n = (_NEXT_X if x_form else _NEXT_E).match(text, pos)
        if n and (n.group(1) is None or int(n.group(1)) == season) and int(n.group(2)) > last:
            last, pos = int(n.group(2)), n.end()
            continue
        r = _NEXT_RANGE.match(text, pos)
        if r and int(r.group(1)) > last:
            last, pos = int(r.group(1)), r.end()
            continue
        break
    return first, last


def span(name, season):
    """The Wizard's span(): (first, last) for two or three episodes in a row, else None."""
    got = episodes(name, season)
    if got and 1 <= got[1] - got[0] <= 2:
        return got
    return None


def _int(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _numbers(info):
    """The (season, episode) pairs what plays may be known by: the release order's and TMDb's."""
    pairs = []
    for s, e in ((info.get('season'), info.get('episode')),
                 (info.get('tmdb_season'), info.get('tmdb_episode'))):
        s, e = _int(s), _int(e)
        if s is not None and e is not None and (s, e) not in pairs:
            pairs.append((s, e))
    return pairs


def _read():
    try:
        import xbmcgui
        text = xbmcgui.Window(10000).getProperty(PROPERTY)
        return json.loads(text) if text else None
    except Exception:
        return None


def _player_total():
    """The length of the file Kodi plays (seconds), 0 when unknown."""
    try:
        import xbmc
        value = xbmc.Player().getTotalTime()
        return float(value) if isinstance(value, (int, float)) else 0.0
    except Exception:
        return 0.0


def published(info, wait=0.0, read=None, sleep=time.sleep, clock=time.monotonic, total=None):
    """The Wizard's mark for what plays: only for this title (TMDb id), season and episode, else None. A "pending"
    mark (the file's length not known yet) is waited for up to `wait` seconds; still pending, it is returned as it is
    (its episodes without parts). A placed mark is of the file that plays: its length is the player's (a mark a
    failed play left behind is not -- the reviewer)."""
    read = read or _read
    deadline = clock() + max(0.0, float(wait or 0))
    while True:
        value = read()
        d = _valid(value, info)
        if d is not None and d.get('total'):
            playing_total = _player_total() if total is None else float(total or 0)
            if playing_total > 0 and abs(playing_total - d['total']) > 5:
                return None
        if d is None or not d.get('pending') or clock() >= deadline:
            return d
        sleep(0.25)


def _valid(value, info):
    if not isinstance(value, dict):
        return None
    tmdb = str(info.get('tmdb_id') or '').strip()
    if not tmdb or str(value.get('tmdb') or '').strip() != tmdb:
        return None
    first, last = _int(value.get('first')), _int(value.get('last'))
    season, episode = _int(value.get('season')), _int(value.get('episode'))
    if None in (first, last, season, episode) or not 1 <= last - first <= 2 or not first <= episode <= last:
        return None
    if (season, episode) not in _numbers(info):
        return None
    d = {'first': first, 'last': last, 'season': season, 'episode': episode, 'source': 'wizard'}
    if value.get('pending'):
        d['pending'] = True
        return d
    parts = value.get('parts')
    try:
        parts = [(float(a), float(b)) for a, b in parts]
    except Exception:
        parts = None
    total = value.get('total')
    try:
        total = float(total)
    except (TypeError, ValueError):
        total = 0.0
    if (parts and len(parts) == last - first + 1 and total > 0 and parts[0][0] == 0
            and all(b - a >= 60 for a, b in parts) and all(parts[i][1] == parts[i + 1][0]
                                                         for i in range(len(parts) - 1))
            and abs(parts[-1][1] - total) < 1):
        d['parts'], d['total'] = parts, total
        d['cut'] = 'chapter' if value.get('cut') == 'chapter' else 'split'
    return d


def playing(info, wait=0.0, read=None, sleep=time.sleep, clock=time.monotonic):
    """The file's episodes when what plays holds more than one: the Wizard's mark, else the playing release's own name
    (when it holds the episode that plays). None for a single episode, a film, or nothing known."""
    try:
        d = published(info, wait=wait, read=read, sleep=sleep, clock=clock)
        if d:
            return d
        name = str(info.get('picked_release') or '').strip()
        for season, episode in _numbers(info):
            sp = span(name, season)
            if sp and sp[0] <= episode <= sp[1]:
                return {'first': sp[0], 'last': sp[1], 'season': season, 'episode': episode, 'source': 'name'}
    except Exception:
        pass
    return None


def fits(name, d):
    """A subtitle made for a file of the same episodes: timed to the whole file."""
    return bool(d) and span(name, d['season']) == (d['first'], d['last'])


def family(name, season):
    """A release name with its episode number left out ("strike.back.s01e#.720p.hdtv.x264-bia"): two subtitles of
    one release series for two episodes have the same family. '' when the name names no single episode of `season`."""
    got = episodes(name, season)
    if not got or got[0] != got[1]:
        return ''
    text = _SEP.sub('.', str(name or '').lower()).strip('.')
    text = re.sub(r'\.(srt|sub|ass|ssa|vtt|zip)$', '', text)
    m = _START.search(text)
    if not m:
        return ''
    return text[:m.start()] + '%de#' % int(season) + text[m.end():]


def conflicts(name, season, episode, d=None):
    """None when a name's episodes say nothing about an episode guard (no SxxEyy of this season); else whether it is
    another episode's. While a file of several episodes plays (d), a name of exactly that file's episodes is not."""
    got = episodes(name, season)
    if not got:
        return None
    if d and got == (d['first'], d['last']):
        return False
    return not (got[0] == got[1] == _int(episode))


# --- times -------------------------------------------------------------------------------------------------------

_TIME = re.compile(r'(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})(\s*-->\s*)(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})')
_BLOCKS = re.compile(r'\r?\n[ \t]*\r?\n(?:[ \t]*\r?\n)*')


def _ms(h, m, s, f):
    return ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + int(f.ljust(3, '0')[:3])


def _stamp(ms):
    ms = max(0, int(round(ms)))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return '%02d:%02d:%02d,%03d' % (h, m, s, ms)


def cues(text):
    """[(start_ms, end_ms, body)] of an SRT, in its own order; None when it is not one (no timed block)."""
    if not isinstance(text, str):
        return None
    out = []
    for block in _BLOCKS.split(text.lstrip('﻿').strip()):
        m = _TIME.search(block)
        if not m:
            continue
        start, end = _ms(*m.group(1, 2, 3, 4)), _ms(*m.group(6, 7, 8, 9))
        body = block[m.end():].lstrip('\r\n').rstrip()
        out.append((start, end, body))
    return out or None


def _write(items):
    return '\n'.join('%d\n%s --> %s\n%s\n' % (i, _stamp(a), _stamp(b), body.replace('\r\n', '\n'))
                     for i, (a, b, body) in enumerate(items, 1))


def place(text, seconds):
    """A subtitle with every time moved `seconds` later (its part's start in the file). None when it is not an SRT."""
    got = cues(text)
    if got is None:
        return None
    shift = int(round(float(seconds) * 1000))
    return _write([(a + shift, b + shift, body) for a, b, body in got])


def join(pieces):
    """One subtitle of the file's episodes: pieces = [(text, start_s, end_s)], each episode's subtitle put at its part
    (a line of an episode that starts after its part ends -- a single episode's trailer of the next -- is left out).
    None when none of them is an SRT."""
    items = []
    for text, start, end in pieces:
        got = cues(text)
        if not got:
            continue
        shift, stop = int(round(float(start) * 1000)), int(round(float(end) * 1000))
        for a, b, body in got:
            a, b = a + shift, b + shift
            if a >= stop:
                continue
            items.append((a, min(b, stop), body))
    if not items:
        return None
    items.sort(key=lambda c: c[0])
    return _write(items)
