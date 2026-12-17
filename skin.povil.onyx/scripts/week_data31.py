"""On-demand, profile-local weekly charts. Missing calendar days are left blank."""
import datetime as dt
from studio_core21 import chart, obj, roll_chart, rows, seconds, tmdb_art

DAY = 86400


def snapshot(top, kind, saved, now):
    ids = top.get(kind)
    at = top.get(kind + '_at', top.get('at'))
    if not isinstance(ids, list) or not 5 <= len(ids) <= 10 or type(at) is not int or not 0 < at <= now:
        return {}
    if any(type(v) is not int or not 0 < v < 100000000 for v in ids) or len(set(ids)) != len(ids):
        return {}
    current = [str(v) for v in ids]
    previous = top.get(kind + '_previous', saved.get(kind))
    pair = roll_chart(previous, current, at, now)
    history = top.get(kind + '_days', [])
    days = {}
    # Seed the old version's last observation once when upgrading.
    if pair and pair.get('before'):
        history = [dict(ids=pair['before'], at=pair['since'])] + (history[-7:] if isinstance(history, list) else [])
    for entry in (history[-8:] if isinstance(history, list) else []) + [dict(at=at, ids=ids)]:
        if not isinstance(entry, dict):
            continue
        stamp = entry.get('at')
        order = chart(entry.get('ids'))
        if order and type(stamp) is int and 0 < stamp <= at and 0 <= now - stamp < 8 * DAY:
            key = dt.date.fromtimestamp(stamp)
            if key not in days or stamp >= days[key][0]:
                days[key] = stamp, order
    return dict(ids=current, at=at, days=days, pair=pair or {})


def series(data, ident, now):
    today = dt.date.fromtimestamp(now)
    points = []
    for offset in reversed(range(7)):
        day = today - dt.timedelta(days=offset)
        ids = data.get('days', {}).get(day, (0, []))[1]
        points.append((day.strftime('%d.%m'), ids.index(ident) + 1 if ident in ids else 0))
    return points


def visit(old, session, kind, data, now):
    """Keep a stable comparison throughout one Kodi session, separately for each tab."""
    old = old if isinstance(old, dict) else {}
    past = old.get('previous') if old.get('session') == session else old.get('current')
    if not isinstance(past, dict) or type(past.get('when')) is not int or not 0 < past['when'] <= now:
        past = {}
    current = dict(when=now, ids=data.get('ids', []))
    return dict(session=session, current=current, previous=past)


def collection(base, kind, ids):
    """Read only IDs in the row. An in-progress title is not a completed movie."""
    if not ids:
        return set(), set()
    watched, following = set(), set()
    args = tuple(ids)
    query = ' WHERE media_id IN (%s)' % ','.join('?' for _ in args)
    clause = " AND db_type='movie'" if kind == 'movie' else " AND db_type IN ('episode','tvshow')"
    for db in ('watched.db', 'traktcache.db'):
        for (value,) in rows(base / db, 'SELECT DISTINCT media_id FROM watched_status' + query + clause, args):
            watched.add(str(value))
        if kind == 'tvshow':
            for (value,) in rows(base / db, 'SELECT DISTINCT media_id FROM progress' + query + clause, args):
                following.add(str(value))
    return watched, following


def movement_list(items):
    return sorted((d for d in items if d['change'].startswith('up')),
                  key=lambda d: (-int(d['change'][2:]), d['rank']))


def entries(items, previous):
    old = chart(previous.get('ids'))
    if not old or len(items) != 10:
        return []
    return [dict(d, reason='כניסה לעשירייה') for d in items if d['num'] not in old]


def date(value):
    try:
        return dt.date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def returned(info, start, today):
    seasons = info.get('season_data')
    if not isinstance(seasons, list):
        return []
    return [(day, 'עונה %d עלתה' % number) for item in seasons[:180] if isinstance(item, dict)
            for number in [seconds(item.get('season_number'))] if number > 1
            for day in [date(item.get('air_date'))] if day and start < day <= today]


def releases(base, kind, previous, now, exclude):
    """POV metadata only. Never treat the time a cache entry was downloaded as its release date."""
    when = previous.get('when')
    if type(when) is not int or not 0 < when < now:
        return []
    start, today = dt.date.fromtimestamp(when), dt.date.fromtimestamp(now)
    if start >= today:
        return []
    db = base / 'metacache.db'
    ids = []
    if kind == 'tvshow':
        for fname in ('watched.db', 'traktcache.db'):
            for table in ('watched_status', 'progress'):
                ids += [str(v) for v, in rows(base / fname, 'SELECT media_id FROM ' + table +
                        " WHERE db_type IN ('tvshow','episode') GROUP BY media_id ORDER BY MAX(last_played) DESC LIMIT 36")]
        ids += [str(v) for v, in rows(base / 'watched.db', "SELECT tmdb_id FROM favorites WHERE db_type='tvshow' LIMIT 40")]
        ids = list(dict.fromkeys(ids))[:72]
        if not ids:
            return []
    sql = 'SELECT tmdb_id,meta FROM metadata WHERE db_type=? AND length(meta)<450000'
    if ids:
        sql += ' AND tmdb_id IN (%s)' % ','.join('?' for _ in ids)
    result, found = [], set(exclude)
    for ident, raw in rows(db, sql + ' ORDER BY rowid DESC LIMIT 160', (kind, *ids)):
        ident = str(ident)
        info = obj(raw)
        if (not ident.isdigit() or not 0 < len(ident) <= 8 or ident in found or info.get('adult')
                or str(info.get('tmdb_id')) != ident or not isinstance(info.get('title'), str)):
            continue
        poster = tmdb_art(info.get('poster'))
        if not poster:
            continue
        events = []
        if kind == 'movie':
            day = date(info.get('premiered'))
            if day and start < day <= today:
                events.append((day, 'סרט חדש'))
        else:
            events = returned(info, start, today)
        if not events:
            continue
        day, label = max(events)
        found.add(ident)
        result.append(dict(num=ident, kind=kind, title=info['title'], poster=poster,
                           bg=tmdb_art(info.get('fanart')), year=str(info.get('year', '')),
                           reason=label + '  ·  ' + day.strftime('%d.%m'), stamp=day,
                           change='', rank=0, played=False))
    result.sort(key=lambda d: d['stamp'], reverse=True)
    return result[:20]
