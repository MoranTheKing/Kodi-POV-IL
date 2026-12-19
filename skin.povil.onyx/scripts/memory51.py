"""On-demand journey and cast data. No Kodi startup or background polling."""
import datetime
import json
import re
from pathlib import Path
from studio_core21 import obj, rows, seconds, tmdb_art

DATA = Path(__file__).with_name('journeys51.json')
ID = re.compile(r'[1-9][0-9]{0,8}')


def identity(d):
    return ('movie' if d['kind'] == 'movie' else 'tvshow', str(d['num']))


def art(name, size='w342'):
    return tmdb_art('https://image.tmdb.org/t/p/' + size + str(name or ''))


def date(stamp):
    val = str(stamp or '')
    try:
        if val.isdigit():
            return datetime.date.fromtimestamp(int(val)).isoformat()
        return datetime.date.fromisoformat(val[:10]).isoformat()
    except (OSError, OverflowError, ValueError):
        return ''


class History:
    """Keep movie and TV keys disjoint. A partially watched season is never complete."""
    def __init__(self, u):
        self.finished, self.started, self.recent = {}, {}, {}
        if u.vis('Skin.HasSetting(StudioPrivacy)') or not u.allowed():
            return
        sources = [(u.pov / f, False) for f in ('watched.db', 'traktcache.db')]
        sources.append((u.root / 'addon_data/plugin.video.umbrella/watched.db', True))
        for db, umbrella in sources:
            for done in (True, False):
                if umbrella:
                    table = 'watched WHERE overlay=7' if done else 'progress WHERE curr_time>0'
                    columns = 'media_type,tmdb_id'
                else:
                    table = 'watched_status' if done else 'progress WHERE curr_time>0'
                    columns = 'db_type,media_id'
                sql = 'SELECT '+columns+',season,episode,last_played FROM '+table+' ORDER BY last_played DESC LIMIT 4000'
                for kind, num, s, e, stamp in rows(db, sql):
                    if kind not in ('movie', 'movies', 'episode', 'episodes', 'tvshow', 'tvshows') or not ID.fullmatch(str(num)):
                        continue
                    movie = kind in ('movie', 'movies')
                    pair = ('movie' if movie else 'tvshow', str(num))
                    key = pair + ((0, 0) if movie else (seconds(s), seconds(e)))
                    when = date(stamp)
                    target = self.finished if done else self.started
                    target[key] = max(when, target.get(key, ''))
                    self.recent[pair] = max(when, self.recent.get(pair, ''))

    def mark(self, d):
        pair = identity(d)
        s, e = d.get('season', 0), d.get('episode', 0)
        count = d.get('episodes', 0) if s and not e else 0
        keys = [pair+(s, i) for i in range(1, count+1)] if count else [pair+(s, e)]
        finished = sum(k in self.finished for k in keys)
        d['done'] = finished == len(keys)
        ongoing = any(k in self.started for k in keys)
        if pair[0] == 'tvshow' and not s and not e:
            ongoing = pair in self.recent
        d['seen'] = bool(finished or ongoing)
        d['date'] = max((max(self.finished.get(k, ''), self.started.get(k, '')) for k in keys), default='')
        if pair[0] == 'tvshow' and not s:
            d['date'] = self.recent.get(pair, '')
        d['state'] = ('נצפה' if d['done'] else '%d מתוך %d פרקים' % (finished, count) if finished
                      else 'צפיתם בסדרה' if ongoing and pair[0] == 'tvshow' and not s
                      else 'התחלתם לצפות' if ongoing else '')
        if count and not d['done']:
            d['next_ep'] = next(k[3] for k in keys if k not in self.finished)
        return d


class Collection:
    def __init__(self, history):
        data = json.loads(DATA.read_text(encoding='utf-8-sig'))
        self.routes = data['routes']
        self.fixed = len(self.routes)
        self.records = {}
        for token, meta in data['records'].items():
            num, s, e = (token.split('.') + [0, 0])[:3]
            d = dict(meta, num=num, token=token, kind='tvshow' if s else 'movie', season=int(s), episode=int(e))
            d.update(poster=art(meta['poster']), bg=art(meta.get('bg'), 'w1280'))
            self.records[token] = history.mark(d)

    def find(self, item):
        return next((i for i, route in enumerate(self.routes)
                     if any(identity(self.records[k]) == identity(item) for k in route[3].split())), None)

    def path(self, i, mode=0):
        route = self.routes[i]
        tokens = (route[mode+3] if mode < 3 else route[3]) or route[3]
        return [self.records[k] for k in tokens.split() if mode != 3 or ('.' not in k and self.records[k].get('minutes', 100) >= 60)]

    def options(self, i):
        route = self.routes[i]
        available = [j for j, raw in enumerate(route[3:6]) if raw]
        if ('.' in route[3] or any(self.records[k].get('minutes', 100)<60 for k in route[3].split())) and self.path(i, 3):
            available.append(3)
        return available

    def attach(self, collection, history):
        # Online collections exist only for this window.
        name, entries = collection
        path = []
        for item in entries:
            key = item['token']
            self.records.setdefault(key, history.mark(item))
            path.append(key)
        for i, route in enumerate(self.routes):
            if route[3].split() == path:
                return i
        summary = 'עונות הסדרה לפי תאריך הבכורה.' if entries[0]['kind']=='tvshow' else 'אוסף סרטים מהקטלוג לפי תאריך יציאה.'
        self.routes.append([name, summary, '91D4FC', ' '.join(path), '', ''])
        return len(self.routes)-1

    def covers(self):
        out = []
        for i, route in enumerate(self.routes):
            path = self.path(i)
            pos = following(path)
            d = dict(path[pos or 0], title=route[0], text=route[1], color=route[2], length=len(path),
                     complete=sum(x['done'] for x in path), number=i)
            out.append(d)
        return out


def following(items):
    return next((i for i, item in enumerate(items) if not item['done']), None)


def season_route(d, engine):
    import engine43
    cmd = engine43.route(d, engine)
    if not cmd or d['kind'] != 'tvshow' or not d.get('season'):
        return cmd
    action = 'action=episodes' if engine == 'Umbrella' else 'mode=build_episode_list'
    if engine == 'Umbrella':
        from urllib.parse import quote_plus
        meta = dict(year=d['year'], poster=d['poster'], season_poster=d['poster'], fanart=d['bg'],
                    icon=d['poster'], counts={str(d['season']):d['episodes']}, genre=[], studio=[])
        action += '&meta='+quote_plus(json.dumps(meta, separators=(',', ':')))
    return cmd.replace('action=seasons' if engine == 'Umbrella' else 'mode=build_season_list',
                       action + '&season=' + str(int(d['season'])), 1)


def metadata(u, item):
    pair = identity(item)
    rec = rows(u.pov/'metacache.db', 'SELECT meta FROM metadata WHERE db_type=? AND tmdb_id=? AND length(meta)<220000 ORDER BY rowid DESC LIMIT 1', pair)
    return obj(rec[0][0]) if rec else {}


def local_cast(u, item):
    cast = metadata(u, item).get('cast')
    if not isinstance(cast, list):
        return []
    return [dict(title=c['name'], role=c.get('role') or '', poster=tmdb_art(c.get('thumbnail')),
                 person='', bg=item.get('bg', '')) for c in cast[:40] if isinstance(c, dict) and c.get('name')]


def people(read, item):
    kind, num = identity(item)
    if not ID.fullmatch(num):
        return []
    url = '/3/movie/%s/credits' if kind == 'movie' else '/3/tv/%s/aggregate_credits'
    raw = read((url % num) + '?language=he-IL') or {}
    actors, used = [], set()
    for c in (raw.get('cast') or [])[:65]:
        pid = str(c.get('id'))
        if not ID.fullmatch(pid) or pid in used or not c.get('name') or c.get('adult'):
            continue
        used.add(pid)
        role = c.get('character') or (c.get('roles') or [{}])[0].get('character')
        actors.append(dict(title=c['name'], role=role or '', person=pid,
                           poster=art(c.get('profile_path')), bg=item.get('bg', '')))
    return actors


def filmography(read, person, origin, history):
    pid = person.get('person', '')
    if not ID.fullmatch(pid):
        return []
    result = read('/3/person/'+pid+'/combined_credits?language=he-IL') or {}
    today = datetime.date.today().isoformat()
    found = {}
    for c in (result.get('cast') or [])[:800]:
        if not isinstance(c, dict) or c.get('adult') or c.get('media_type') not in ('movie', 'tv'):
            continue
        tv = c['media_type'] == 'tv'
        key = ('tvshow' if tv else 'movie', str(c.get('id')))
        stamp = date(c.get('release_date') or c.get('first_air_date'))
        name = c.get('name' if tv else 'title')
        if key == identity(origin) or key in found or not ID.fullmatch(key[1]) or not name or not stamp or stamp > today:
            continue
        d = dict(title=name, kind=key[0], num=key[1], year=stamp[:4], role=c.get('character') or '',
                 original=c.get('original_name' if tv else 'original_title') or name,
                 poster=art(c.get('poster_path')), bg=art(c.get('backdrop_path'), 'w1280'),
                 weight=seconds(c.get('vote_count')))
        found[key] = history.mark(d)
    return by_history(found.values())


def by_history(items):
    return sorted(items, key=lambda d:(d['seen'], d['date'], d.get('weight', 0), d['year']), reverse=True)[:120]


def offline_works(u, origin, person, history):
    from studio_core21 import credit_index, credit_key
    name, photo = person['title'], person['poster']
    index = credit_index(u.pov/'metacache.db', identity(origin), [dict(name=name, face=photo)])
    key = credit_key(name, photo)
    works = index.get(key, [])
    for d in works:
        meta = metadata(u, d)
        d.update(role=next((c.get('role') for c in meta.get('cast', []) if isinstance(c, dict)
                            and credit_key(c.get('name'), c.get('thumbnail')) == key), '') or '',
                 bg=tmdb_art(meta.get('fanart')), original=meta.get('original_title'))
        history.mark(d)
    return by_history(works)


def online_collection(read, num):
    if not ID.fullmatch(num):
        return
    data = read('/3/movie/'+num+'?language=he-IL') or {}
    cid = str((data.get('belongs_to_collection') or {}).get('id'))
    if data.get('adult') or not ID.fullmatch(cid):
        return
    data = read('/3/collection/'+cid+'?language=he-IL') or {}
    entries, ids = [], set()
    today = datetime.date.today().isoformat()
    for c in (data.get('parts') or [])[:200]:
        key = str(c.get('id'))
        stamp = date(c.get('release_date'))
        if (c.get('adult') or not ID.fullmatch(key) or not stamp or stamp > today or
                key in ids or not c.get('title') or c.get('media_type', 'movie') != 'movie'):
            continue
        ids.add(key)
        entries.append(dict(num=key, token=key, kind='movie', title=c['title'], year=stamp[:4], date_key=stamp,
                            original=c.get('original_title') or c['title'], poster=art(c.get('poster_path')),
                            bg=art(c.get('backdrop_path'), 'w1280')))
    if num in ids and len(entries)>1:
        name = data.get('name') or 'אוסף סרטים'
        return name, sorted(entries, key=lambda d:d['date_key'])


def search(read, query):
    from urllib.parse import quote
    raw = read('/3/search/multi?language=he-IL&include_adult=false&query='+quote(query[:90], safe='')) or {}
    return [dict(num=str(c['id']), kind='movie' if c['media_type']=='movie' else 'tvshow',
                 title=c.get('title') or c.get('name'), year=(c.get('release_date') or c.get('first_air_date') or '')[:4])
            for c in (raw.get('results') or [])[:20] if c.get('media_type') in ('movie','tv')
            and (c.get('title') or c.get('name')) and ID.fullmatch(str(c.get('id'))) and not c.get('adult')]


def online_seasons(read, num):
    """Single-series fallback. Never infer crossovers from a similar name."""
    if not ID.fullmatch(num):
        return
    data = read('/3/tv/'+num+'?language=he-IL&append_to_response=external_ids') or {}
    name = data.get('name')
    premiere = date(data.get('first_air_date'))
    if data.get('adult') or str(data.get('id')) != num or not premiere or not name:
        return
    today = datetime.date.today().isoformat()
    ids = data.get('external_ids') or {}
    found = {}
    for season in (data.get('seasons') or [])[:180]:
        s = seconds(season.get('season_number'))
        n = seconds(season.get('episode_count'))
        stamp = date(season.get('air_date'))
        if not s or not n or n>2000 or not stamp or stamp>today:
            continue
        found[s] = dict(num=num, token=num+'.'+str(s), kind='tvshow', title=name, year=premiere[:4],
                        season=s, episode=0, episodes=n, aired=stamp[:4], date_key=stamp,
                        original=data.get('original_name') or name, imdb=ids.get('imdb_id'), tvdb=ids.get('tvdb_id'),
                        poster=art(season.get('poster_path') or data.get('poster_path')),
                        bg=art(data.get('backdrop_path'), 'w1280'))
    if found:
        return name, sorted(found.values(), key=lambda x:(x['date_key'], x['season']))
