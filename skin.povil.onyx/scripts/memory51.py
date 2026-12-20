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
    """Read only the active profile. Query the titles on screen, never the last N plays."""
    def __init__(self, u):
        self.finished, self.started, self.recent = {}, {}, {}
        self.u = u
        self.private = u.vis('Skin.HasSetting(StudioPrivacy)') or not u.allowed()
        self.loaded, self.aliases, self.imdb = set(), {}, set()
        self.ranges = {}
        self.video = None
        if self.private:
            return
        self.um = u.root / 'addon_data/plugin.video.umbrella'
        folder = u.root / 'Database'
        # Do not follow a shared master profile's database from another Kodi profile.
        if folder.is_dir():
            files = [f for f in folder.glob('MyVideos*.db') if re.fullmatch(r'MyVideos[0-9]{2,4}', f.stem)]
            # Interrupted Kodi migrations can leave a newer, empty database alongside the working one.
            for candidate in sorted(files, key=lambda f:int(f.stem[8:]), reverse=True):
                if rows(candidate, "SELECT 1 FROM sqlite_master WHERE type='table' AND name='files'"):
                    self.video = candidate
                    break
        if self.video:
            self._plugin_plays()
        for name in ('traktSync.db', 'customTraktSync.db'):
            self._trakt(self.um / name)

    def _plugin_plays(self):
        # Some Kodi installations store a plugin URL without a library item.
        # Only accept a known playback action with unambiguous provider IDs.
        from urllib.parse import urlsplit, parse_qs
        sql = """SELECT p.strPath,f.strFilename,f.lastPlayed FROM files f
                 JOIN path p ON p.idPath=f.idPath WHERE f.playCount>0 AND
                 (p.strPath LIKE 'plugin://plugin.video.pov/%' OR p.strPath LIKE 'plugin://plugin.video.umbrella/%'
                  OR f.strFilename LIKE 'plugin://plugin.video.pov/%' OR f.strFilename LIKE 'plugin://plugin.video.umbrella/%')"""
        for path, file, stamp in rows(self.video,sql):
            try:
                parsed = urlsplit(file if file.startswith('plugin://') else path+file)
                if parsed.scheme!='plugin' or parsed.path not in ('','/'):
                    continue
                args = parse_qs(parsed.query, max_num_fields=80)
                def arg(name):
                    return args.get(name,[''])[0] if len(args.get(name,())) == 1 else ''
                if parsed.netloc=='plugin.video.pov' and arg('mode')=='play_media':
                    kind, num = arg('mediatype'), arg('tmdb_id')
                elif parsed.netloc=='plugin.video.umbrella' and arg('action')=='play_Item':
                    kind = 'episode' if any(k in args for k in ('season','episode','tvshowtitle')) else 'movie'
                    num = arg('tmdb')
                else:
                    continue
                if not ID.fullmatch(num) or kind not in ('movie','episode'):
                    continue
                if kind=='episode' and not (arg('season').isdigit() and ID.fullmatch(arg('episode'))):
                    continue
                if kind=='movie' and ('season' in args or 'episode' in args):
                    continue
                self._add(kind,num,arg('season'),arg('episode'),stamp)
            except (ValueError,AttributeError,TypeError):
                continue

    def _trakt(self, db):
        # Umbrella stores IMDb movie IDs and per-show season ranges in Python repr.
        # Read just those two cache entries. Never evaluate expressions from disk.
        for key, raw in rows(db, "SELECT key,value FROM watched WHERE (key LIKE 'syncMovies%' OR "
                              "key LIKE 'syncTVShows%') AND length(value)<=8000000 ORDER BY date DESC LIMIT 4"):
            if not isinstance(raw, str) or not isinstance(key, str) or not re.fullmatch(r'sync(?:Movies|TVShows)[a-f0-9]{32}', key):
                continue
            if key.startswith('syncMovies'):
                for imdb in re.findall(r"""['"](tt[0-9]{5,11})['"]""", raw):
                    self.imdb.add(imdb)
                continue
            for ids, seasons in re.findall(r'\(\{([^{}]{1,400})\},\s*\d+,\s*\{([^{}]*)\}\)', raw):
                match = re.search(r"""['"]tmdb['"]:\s*['"]?([1-9]\d{0,8})\b""", ids)
                if not match:
                    continue
                pair = ('tvshow', match[1])
                for season, episodes in re.findall(r'(\d{1,4}):\s*\[([^]]*)\]', seasons):
                    for lo, hi in re.findall(r'\((\d{1,5}),\s*(\d{1,5})\)', episodes):
                        if 0 < int(lo) <= int(hi):
                            self.ranges.setdefault(pair+(int(season),), []).append((int(lo), int(hi)))
                            self.recent.setdefault(pair, '')

    def _add(self, kind, num, season, episode, stamp, done=True, imdb=''):
        if kind not in ('movie','movies','tvshow','tvshows','season','episode','episodes'):
            return
        movie = kind in ('movie','movies')
        family = 'movie' if movie else 'tvshow'
        s, e = (0, 0) if movie else (seconds(season), seconds(episode))
        if kind in ('episode','episodes') and not e:
            return
        if kind == 'season' and not s:
            return
        if not ID.fullmatch(str(num)):
            num = self.aliases.get((family, str(imdb)))
            if not num:
                return
        pair = (family, str(num))
        key = pair+(s, e)
        when = date(stamp)
        target = self.finished if done else self.started
        target[key] = max(when, target.get(key, ''))
        self.recent[pair] = max(when, self.recent.get(pair, ''))

    def _batch(self, batch):
        ids = tuple({num for _,num,_ in batch})
        missing = {(kind,num) for kind,num,alias in batch if not alias}
        aliases = {alias for _,_,alias in batch if alias}
        def marks(values):
            return '('+','.join('?' for _ in values)+')'
        if missing:
            # Filmography results often contain TMDb IDs only. Use an exact crosswalk from this profile.
            sql = "SELECT db_type,tmdb_id,imdb_id FROM metadata WHERE tmdb_id IN "+marks(ids)
            for kind,num,imdb in rows(self.u.pov/'metacache.db',sql,ids):
                if (kind,str(num)) in missing and re.fullmatch('tt[0-9]{5,11}',str(imdb)):
                    aliases.add(imdb)
                    self.aliases[kind,imdb] = str(num)
                    if kind == 'movie' and imdb in self.imdb:
                        self._add(kind,num,0,0,'')
        aliases = tuple(aliases)
        def matching(db, table, cols, num, cond='1', imdb=None, done=True):
            clause = 'CAST('+num+' AS TEXT) IN '+marks(ids)
            args = ids
            if imdb and aliases:
                clause += ' OR (COALESCE('+num+",'') IN ('','0','None') AND "+imdb+' IN '+marks(aliases)+')'
                args += aliases
            sql = ('SELECT '+cols+','+(imdb or "''")+' FROM '+table+
                   ' WHERE '+cond+' AND ('+clause+')')
            for kind, ident, s, e, stamp, alt in rows(db, sql, args):
                self._add(kind, ident, s, e, stamp, done, alt)
        for name in ('watched.db','traktcache.db','mdblcache.db'):
            db = self.u.pov/name
            cols = 'db_type,media_id,season,episode,last_played'
            matching(db, 'watched_status', cols, 'media_id')
            matching(db, 'progress', cols, 'media_id', 'CAST(curr_time AS REAL)>0', done=False)
        db = self.um/'watched.db'
        cols = 'media_type,tmdb_id,season,episode,last_played'
        alt = 'imdb_id' if aliases and any(x[1]=='imdb_id' for x in rows(db,'PRAGMA table_info(watched)')) else None
        matching(db, 'watched', cols, 'tmdb_id', 'CAST(overlay AS INTEGER) IN (5,7)', alt)
        alt = 'imdb_id' if aliases and any(x[1]=='imdb_id' for x in rows(db,'PRAGMA table_info(progress)')) else None
        matching(db, 'progress', cols, 'tmdb_id', 'CAST(curr_time AS REAL)>0', alt, False)
        db = self.um/'mdbSync.db'
        matching(db, 'mdb_watched_movies', "'movie',tmdb,0,0,last_watched_at", 'tmdb', imdb='imdb')
        matching(db, 'mdb_watched_episodes', "'episode',show_tmdb,season,episode,last_watched_at",
                 'show_tmdb', imdb='show_imdb')
        if self.video:
            for movie in (True, False):
                kind, table, ident, se = ('movie','movie','idMovie','0,0') if movie else (
                    'tvshow','episode','idShow','v.c12,v.c13')
                sql = ("SELECT u.type,u.value,"+se+",f.lastPlayed,COALESCE(f.playCount,0) FROM "+table+
                       " v JOIN files f ON f.idFile=v.idFile JOIN uniqueid u ON u.media_id=v."+ident+
                       " WHERE u.media_type=? AND ((u.type='tmdb' AND u.value IN "+marks(ids)+")"+
                       (" OR (u.type='imdb' AND u.value IN "+marks(aliases)+")" if aliases else "")+
                       ") AND (f.playCount>0 OR EXISTS (SELECT 1 FROM bookmark b WHERE b.idFile=f.idFile"
                       " AND b.type=1 AND b.timeInSeconds>0))")
                for typ, value, s, e, stamp, plays in rows(self.video, sql, (kind,)+ids+aliases):
                    self._add('movie' if movie else 'episode', value if typ=='tmdb' else '', s, e,
                              stamp, seconds(plays)>0, value)

    def prime(self, items):
        if self.private or not self.u.allowed() or self.u.vis('Skin.HasSetting(StudioPrivacy)'):
            return
        batch = set()
        for d in items:
            kind,num = identity(d)
            if not ID.fullmatch(num):
                continue
            if kind == 'movie' and seconds(d.get('played')):
                self._add(kind,num,0,0,'')
            elif kind == 'movie' and 0 < seconds(d.get('pct')) < 100:
                self._add(kind,num,0,0,'',False)
            imdb = str(d.get('imdb') or '')
            if not re.fullmatch('tt[0-9]{5,11}', imdb):
                imdb = ''
            if imdb:
                self.aliases[kind,imdb] = num
                if kind == 'movie' and imdb in self.imdb:
                    self._add(kind,num,0,0,'')
            if (kind,num) not in self.loaded or (imdb and (kind,num,imdb) not in self.loaded):
                batch.add((kind,num,imdb))
                self.loaded.update(((kind,num), (kind,num,imdb)))
        pending = list(batch)
        for offset in range(0,len(pending),400):
            self._batch(pending[offset:offset+400])

    def mark(self, d):
        if not self.private and (identity(d) not in self.loaded or
                                 (d.get('imdb') and identity(d)+(str(d['imdb']),) not in self.loaded)):
            self.prime((d,))
        pair = identity(d)
        s, e = d.get('season', 0), d.get('episode', 0)
        count = d.get('episodes', 0) if s and not e else 0
        keys = [pair+(s,i) for i in range(1,count+1)] if count else [pair+(s,e)]
        full = pair+(0,0)
        season = pair+(s,0)
        ranges = self.ranges.get(pair+(s,), ())
        def complete(k):
            return (k in self.finished or full in self.finished or season in self.finished or
                    any(lo <= k[3] <= hi for lo,hi in ranges))
        missing = [k for k in keys if not complete(k)]
        finished = len(keys)-len(missing)
        d['done'] = not missing
        ongoing = any(k in self.started for k in keys)
        if pair[0] == 'tvshow' and not s and not e:
            ongoing = pair in self.recent
        d['seen'] = bool(finished or ongoing)
        d['date'] = max((max(self.finished.get(k,''),self.started.get(k,'')) for k in keys), default='')
        d['date'] = max(d['date'], self.finished.get(full,''), self.finished.get(season,''))
        if pair[0] == 'tvshow' and not s:
            d['date'] = self.recent.get(pair, '')
        d['state'] = ('נצפה' if d['done'] else '%d מתוך %d פרקים' % (finished, count) if finished
                      else 'צפיתם בסדרה' if ongoing and pair[0] == 'tvshow' and not s
                      else 'התחלתם לצפות' if ongoing else '')
        d.pop('next_ep', None)
        if count and missing:
            d['next_ep'] = missing[0][3]
        return d


class Collection:
    def __init__(self, history):
        data = json.loads(DATA.read_text(encoding='utf-8-sig'))
        self.routes = data['routes']
        self.fixed = len(self.routes)
        self.records = {}
        # Season records share show-level fields only. Older bundles store all fields per entry.
        series = data.get('series', {})
        for token, meta in data['records'].items():
            num, s, e = (token.split('.') + [0, 0])[:3]
            if s and num in series:
                meta = dict(series[num], **meta)
            d = dict(meta, num=num, token=token, kind='tvshow' if s else 'movie', season=int(s), episode=int(e))
            d.update(poster=art(meta['poster']), bg=art(meta.get('bg'), 'w1280'))
            self.records[token] = d
        history.prime(self.records.values())
        for d in self.records.values():
            history.mark(d)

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
        history.prime(entries)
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

    def order(self, i, pref):
        value = pref.get(str(i), 0)
        return value if type(value) is int and value in self.options(i) else 0

    def covers(self, pref=None):
        out = []
        for i, route in enumerate(self.routes):
            path = self.path(i, self.order(i, pref or {}))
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


def actor_index(actors, name, picture):
    # The provider and TMDb can order the cast differently. Never match by position.
    from urllib.parse import unquote
    if picture.startswith('image://'):
        picture = unquote(picture[8:].rstrip('/'))
    face = tmdb_art(picture).rsplit('/',1)[-1]
    by_face = [i for i,a in enumerate(actors) if face and a['poster'].endswith('/'+face)]
    if len(by_face) == 1:
        return by_face[0]
    by_name = [i for i,a in enumerate(actors) if name and a['title'].strip().casefold() == name.strip().casefold()]
    if len(by_name)==1 and (not by_face or by_name[0] in by_face):
        return by_name[0]


def people(read, item):
    kind, num = identity(item)
    if not ID.fullmatch(num):
        return []
    url = '/3/movie/%s/credits' if kind == 'movie' else '/3/tv/%s/aggregate_credits'
    raw = read((url % num) + '?language=he-IL') or {}
    actors, used = [], set()
    for c in (raw.get('cast') or [])[:100]:
        if not isinstance(c, dict):
            continue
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
        name = c.get('name' if tv else 'title') or c.get('original_name' if tv else 'original_title')
        if key == identity(origin) or key in found or not ID.fullmatch(key[1]) or not name or not stamp or stamp > today:
            continue
        d = dict(title=name, kind=key[0], num=key[1], year=stamp[:4], role=c.get('character') or '',
                 original=c.get('original_name' if tv else 'original_title') or name,
                 poster=art(c.get('poster_path')), bg=art(c.get('backdrop_path'), 'w1280'),
                 weight=seconds(c.get('vote_count')))
        found[key] = d
    history.prime(found.values())
    return by_history(history.mark(d) for d in found.values())


def by_history(items):
    return sorted(items, key=lambda d:(d['seen'], d['date'], d.get('weight', 0), d['year']), reverse=True)[:120]


def offline_works(u, origin, person, history):
    from studio_core21 import credit_index, credit_key
    name, photo = person['title'], person['poster']
    index = credit_index(u.pov/'metacache.db', identity(origin), [dict(name=name, face=photo)])
    key = credit_key(name, photo)
    works = index.get(key, [])
    history.prime(works)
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
