# -*- coding: utf-8 -*-
"""A file that holds another episode than its name says (0.3.137).

Blu-ray sets count the episodes of some seasons otherwise than television did:
"How I Met Your Mother" S04E22 of the Blu-ray is what every Hebrew subtitle
calls S04E23 (a viewer's log, Dec 2026). None of the subtitles offered for such
a file fits, and the right ones stand under another number. When subsync has
tried what there is, it asks here once for those of the episode after and the
one before. What the file's own subtitle track proved is remembered for the
file and stands first in its list from then on.
"""
import hashlib
import json
import os
import re
import threading
import time
import urllib.parse

_FILE = ('special://profile/addon_data/service.subtitles.kodipovilai/'
         'other_episode.json')
_MOST = 300
AGAIN_S = 14 * 86400        # nothing fitted: searched again after so long
SOON_S = 86400              # ... and when there was nothing to try
ROWS = 3                    # subtitles tried of each of the two episodes
_LAST = {'opensubtitles': 1, 'ktuvit': 2}       # they allow few downloads a day
_LOCK = threading.Lock()


def _number(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return 0


def _path():
    try:
        import xbmcvfs
        return xbmcvfs.translatePath(_FILE)
    except Exception:
        return ''


def _read():
    try:
        with open(_path(), 'r', encoding='utf-8') as f:
            rows = json.load(f)
        return rows if isinstance(rows, dict) else {}
    except Exception:
        return {}


def _keys(info, playing, cut):
    """The file by its content, and by its name: the address of a debrid
    service is another one every evening, and the content is only known once
    the film runs. A name without the group that made the file ("Show S04E22
    1080p BluRay") may be anybody's: it stands for nothing here."""
    show = str(info.get('imdb_id') or info.get('tmdb_id') or '').strip().lower()
    season, episode = _number(info.get('season')), _number(info.get('episode'))
    if not show or season < 1 or episode < 1:
        return []
    try:
        from resources.lib import release_match
        parts = release_match.parse(playing or '')
        whole = parts['group'] and (parts['source'] or parts['resolution'])
    except Exception:
        whole = False
    name = re.sub(r'[^a-z0-9]+', '.', playing.lower()).strip('.') if whole else ''
    return [hashlib.sha1('|'.join((show, str(season), str(episode), what))
                         .encode('utf-8', 'replace')).hexdigest()[:24]
            for what in (cut, name) if what]


def known(info, playing='', cut=''):
    """What is known of the file: a row ({'episode', 'link', 'source',
    'release'}), one without a link when nothing beside it fitted lately, or
    None when nobody has looked. The content has the last word: two files can
    bear one name."""
    rows = _read()
    for key in _keys(info, playing, cut) if rows else ():
        row = rows.get(key)
        if not isinstance(row, dict) or (
                cut and row.get('cut') and row['cut'] != cut):
            continue
        if row.get('link') or 0 < (
                row.get('till') or 0) - time.time() <= AGAIN_S:
            return row
    return None


def open_question(info, playing='', cut=''):
    return bool(_keys(info, playing, cut)) and known(info, playing, cut) is None


def remember(info, playing, cut, row, tried=0):
    """`row`: the one that was proven, or {} after `tried` others (0 too when
    a site did not answer). What cannot be written is found again next time."""
    try:
        _write(info, playing, cut, row, tried)
    except Exception as e:
        from resources.lib import kodi_utils
        kodi_utils.log('other episode: not remembered: {0!r}'.format(e),
                       level='WARNING')


def _write(info, playing, cut, row, tried):
    kept = {name: row[name] for name in ('episode', 'link', 'source', 'release')
            if row.get(name)}
    kept.update(at=int(time.time()), cut=cut or '')
    if not kept.get('link'):
        kept['till'] = kept['at'] + (AGAIN_S if tried else SOON_S)
    with _LOCK:
        path, rows = _path(), _read()
        if not path:
            return
        rows.update(dict.fromkeys(_keys(info, playing, cut), kept))
        rows = dict(sorted(rows.items(), key=lambda item: (
            item[1].get('at') or 0) if isinstance(item[1], dict) else 0)[-_MOST:])
        tmp = '{0}.{1}.tmp'.format(path, os.getpid())
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(rows, f, ensure_ascii=False)
        os.replace(tmp, path)


def beside(info):
    """The numbers of the episodes to ask for: the next one, the one before."""
    episode = _number(info.get('episode'))
    return [n for n in (episode + 1, episode - 1) if episode > 0 and n > 0]


def as_episode(info, episode):
    """`info` as if that episode of the season played. Its release gets the
    number too: the sites' rows are ordered by how close they are to it."""
    season, now = _number(info.get('season')), _number(info.get('episode'))
    out = {name: value for name, value in info.items() if name not in (
        '_list_pending', 'tmdb_season', 'tmdb_episode', 'dbid')}
    out.update(season=str(season), episode=str(episode))
    numbered = re.compile(r'(?i)(?<![a-z0-9])(s0*%d[ ._-]*e|0*%dx)0*%d(?!\d)'
                          % (season, season, now))
    path = str(info.get('filepath') or '')
    for name in (info.get('picked_release'), info.get('tagline'),
                 info.get('label'), '' if '://' in path else os.path.basename(path)):
        if numbered.search(str(name or '')):
            out['picked_release'] = numbered.sub(
                lambda m: '%s%02d' % (m.group(1), episode), name)
            break
    return out


def _payload(link):
    try:
        got = json.loads(urllib.parse.unquote(link or ''))
        return got if isinstance(got, dict) else {}
    except (TypeError, ValueError):
        return {}


def number(payload):
    """The episode under which a row of such a file was found; 0 for all others."""
    return _number((payload or {}).get('other'))


def own(payload, info):
    """`info` of the row itself: the community's archive keeps a subtitle as
    what it is, not as what the file calls itself."""
    return as_episode(info, number(payload)) if number(payload) else info


def rows(info, episode):
    """(up to ROWS human Hebrew subtitles of that episode, of different
    releases, last those of the sites that count downloads; whether every
    site answered)."""
    from resources.lib import subs_engine_bridge, subsync
    its = as_episode(info, episode)
    if subs_engine_bridge.providers_busy():
        subs_engine_bridge.wait_for_providers(12)
    found, whole = subs_engine_bridge.search_quietly(its)
    found = {row.get('link'): row for row in found
             if row.get('_engine_kind') == 'human_he'}
    order = sorted(found.values(), key=lambda row: _LAST.get(str(
        _payload(row.get('link')).get('source') or '').lower(), 0))
    out = []
    for link in subsync.diverse_human_alternatives(order, limit=ROWS, info=its):
        payload = dict(_payload(link), other=episode)
        out.append({
            'episode': episode, 'release': payload.get('filename') or '',
            'source': (found[link].get('filename') or '').split(' · ')[0],
            'link': urllib.parse.quote(json.dumps(payload, ensure_ascii=False))})
    return out, whole


def first_row(info):
    """The remembered subtitle as a row of the list, or None."""
    if not os.path.isfile(_path()):
        return None
    from resources.lib import subsync
    row = known(info, subsync.playing_release(info), subsync._known_cut_signature(info))
    if not row or not row.get('link'):
        return None
    return {
        'filename': '{0} · פרק {1} · מתאים לקובץ הזה · 100%  —  {2}'.format(
            row.get('source') or 'כתובית', row.get('episode'), row.get('release') or ''),
        'language': 'he', 'link': row['link'], 'sync': 'true', 'rating': '5',
        'is_hi': False, 'is_hd': False, '_engine_kind': 'human_he', '_pct': 100,
        '_double_sibling': True}
