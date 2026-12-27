"""On-demand enrichment of the active profile. No imports or work at Home."""
import datetime as dt
import re
import time

import catalog22
import lineup40 as cal
import evidence43
from studio_core21 import availability, digest, load, rows, tmdb_art

CACHE = 'arrivals-42.json'
DAY = 86400


def identity(d):
    return d['kind'], d['num']


def fresh(stamp, now, ttl):
    return type(stamp) in (int, float) and 0 <= now-stamp < ttl


def image_info(raw, kind, num, api=False):
    if not isinstance(raw, dict) or raw.get('adult') or str(raw.get('id' if api else 'tmdb_id')) != num:
        return
    name = cal.text(raw.get('title') if kind == 'movie' else (raw.get('name') if api else raw.get('tvshowtitle') or raw.get('title')))
    if not name:
        return
    date = cal.as_date(raw.get('release_date') or raw.get('premiered') or raw.get('first_air_date'))
    imdb = raw.get('imdb_id') or ''
    return dict(kind=kind, num=num, title=name, he='', year=str(date.year) if date else '',
                imdb=imdb if isinstance(imdb, str) and re.fullmatch(r'tt[0-9]{5,11}', imdb) else '',
                poster=catalog22.picture(raw.get('poster_path'), 'w342') if api else tmdb_art(raw.get('poster')),
                bg=catalog22.picture(raw.get('backdrop_path'), 'w780') if api else tmdb_art(raw.get('fanart')))


def local(base, kind, ids):
    out = {}
    for offset in range(0, len(ids), 12):
        keys = ids[offset:offset+12]
        sql = 'SELECT tmdb_id,meta FROM metadata WHERE db_type=? AND length(meta)<=620000 AND tmdb_id IN ('+','.join('?' for _ in keys)+')'
        for num, blob in rows(base/'metacache.db', sql, [kind]+keys):
            out[str(num)] = image_info(cal.decode(blob), kind, str(num))
    return out


def watched(u, ctx, kind, ids):
    if not ids:
        return set()
    cond = "db_type='movie'" if kind == 'movie' else "db_type IN ('tvshow','episode')"
    sql = 'SELECT media_id,season,episode FROM watched_status WHERE '+cond+' AND media_id IN ('+','.join('?' for _ in ids)+')'
    dbs = ['watched.db']+[k+'cache.db' for k in ctx['data']['services']]
    return {(str(n),cal.number(s),cal.number(e)) for name in dbs for n,s,e in rows(u.pov/name, sql, ids)}


def recommendations(u, ctx):
    top = load(u.root/'addon_data/plugin.program.kodipovilwizard/community_top.json', 32000)
    result = []
    for name, kind in [('movie','movie'), ('tv','tvshow')]:
        ids = top.get(name)
        if not isinstance(ids, list):
            continue
        ids = list(dict.fromkeys(str(n) for n in ids[:10] if type(n) is int and 0<n<100000000))
        if len(ids) < 5:
            continue
        entries = local(u.pov, kind, ids)
        seen = {n for n,_,_ in watched(u, ctx, kind, ids)}
        for n in ids:
            item = entries.get(n)
            if item and n not in seen and not hidden(ctx, kind, n):
                he = availability(ctx['cache'], n) if kind=='movie' else ''
                result.append(dict(item, tag='נצפה בבילד', he=he, source='build'))
    return result


def hidden(ctx, kind, n):
    return digest(('film' if kind=='movie' else 'series', n)) in ctx['hidden']


def episode(item, raw, seen, today):
    if not isinstance(raw, dict) or str(raw.get('show_id') or item['num']) != item['num']:
        return
    s, e = cal.number(raw.get('season_number'),999), cal.number(raw.get('episode_number'),9999)
    date = cal.as_date(raw.get('air_date'))
    if not s or not e or not date or not 0 <= (today-date).days < 7 or (item['num'],s,e) in seen:
        return
    return dict(item, season=s, episode=e, day=date, tag='עונה חדשה' if e==1 and s>1 else 'פרק חדש')


def subtitle_job(u, item):
    """Use the installed subtitle service's deduplicating queue, never translate or play."""
    import importlib.util
    if not u.vis('System.AddonIsEnabled(service.subtitles.kodipovilai)'):
        return False
    import povil_place
    path = povil_place.path('special://home/addons/service.subtitles.kodipovilai/resources/lib/he_sub_match.py')
    spec = importlib.util.spec_from_file_location('onyx_he_match', path)
    service = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(service)
    if not service._enabled() or not u.allowed():
        return False
    payload = dict(tmdb=item['num'], type='movie', season='0', episode='0', imdb=item['imdb'],
                   year=item['year'], title=item['title'], tvshow='', mk=item['num']+':movie:0:0:he')
    if service._cache_entry(payload['mk']) is not None:
        return False
    return service._enqueue_warm(payload['mk'], payload)


def refresh(u, ctx, valid, pause, send, reader=None, queue=subtitle_job):
    """One worker per open screen. Stop between requests and revalidate before every write."""
    now = time.time()
    today = ctx['data']['today']
    path = u.store/CACHE
    state = load(path, 360000)
    history = state.get('records')
    history = history if isinstance(history, dict) else {}
    recent = state.get('jobs')
    recent = recent if isinstance(recent, dict) else {}
    jobs = {k:v for k,v in recent.items() if cal.number(k) and fresh(v,now,3600)}
    movies = list(ctx['movies'])
    seen = {n for n,_,_ in watched(u, ctx, 'movie', movies)}
    movies = [n for n in movies if n not in seen]
    shows = ctx['data'].get('tracked',[])
    seen = watched(u, ctx, 'tvshow', shows)
    pool = {identity(d):d for d in ctx['items']}
    fallback = list(ctx['suggestions'])
    cache = ctx['cache']
    known = {}
    pending = set()
    offline = False
    attempted = False

    def emit(done=False):
        if valid():
            values = sorted(pool.values(), key=lambda d:d['day'], reverse=True)
            send(values or fallback, done, offline)

    def get(url):
        nonlocal reader, offline, attempted
        if not valid():
            raise InterruptedError
        try:
            if reader is None:
                reader = catalog22.provider(u)
            attempted = True
            raw = reader(url)
            if not isinstance(raw, dict):
                offline = True
                return {}
            return raw
        except InterruptedError:
            if not valid():
                raise
            offline = True
            return {}
        except Exception:
            offline = True
            return {}

    def match(n):
        he = availability(cache,n)
        if not he or n not in known:
            return
        day = dt.date.fromtimestamp(float(cache[n+':movie:0:0:he']['ts']))
        if 0 <= (today-day).days < 7:
            pool['movie',n] = dict(known[n], day=day, he=he, tag='עברית מובנית' if he.startswith('דווח') else 'נמצאה עברית')

    def apply(item, info):
        n = item['num']
        if item['kind']=='tvshow':
            record = episode(item, info.get('last_episode_to_air'), seen, today)
            if record:
                record['he'] = availability(cache,n,record['season'],record['episode'])
                old = pool.get(identity(record))
                if not old or old['day'] < record['day'] or not old.get('poster'):
                    pool[identity(record)] = record
            return
        known[n] = item
        match(n)

    missing = []
    for kind, ids in [('tvshow',shows),('movie',movies)]:
        for n in ids:
            key = kind+n
            saved = history.get(key)
            if isinstance(saved,dict) and fresh(saved.get('at'), now, DAY*7):
                item = image_info(saved, kind, n, True)
                if item:
                    apply(item, saved)
                    if fresh(saved['at'],now, 6*3600 if kind=='tvshow' else 3*DAY):
                        continue
            if (kind,n) not in pool:
                missing.append((kind,n))
    if not valid():
        return
    emit()
    # Keep the budget shared across visits. Do not flood a service on a large watchlist.
    eligible = []
    for n in movies:
        entry = cache.get(n+':movie:0:0:he')
        if (n in jobs or ('movie',n) in pool or
                isinstance(entry,dict) and fresh(entry.get('ts'),now,3600)):
            continue
        eligible.append(n)
    movie_ids = list(dict.fromkeys([n for n in movies if availability(cache,n)]+eligible[:8]))
    meta = local(u.pov, 'movie', movie_ids[:30])
    for n,item in meta.items():
        if item:
            apply(item, {})
    def enqueue():
        for n in eligible:
            if len(jobs)>=2 or not valid():
                break
            if n in known and n not in jobs and ('movie',n) not in pool:
                try:
                    if queue(u, known[n]):
                        pending.add(n)
                        jobs[n] = now
                except (OSError, ImportError, RuntimeError, TypeError, AttributeError):
                    break
    enqueue()
    emit()
    # Limit TMDB traffic per profile even when the user opens the panel repeatedly.
    can_fetch = not fresh(state.get('attempt'),now,180)
    if can_fetch:
        tv = [v for v in missing if v[0]=='tvshow']
        films = [v for v in missing if v[0]=='movie' and v[1] not in meta and
                 (availability(cache,v[1]) or v[1] in eligible[:2])]
        tasks = films[:1]+tv[:4]+films[1:2]
        for kind,n in tasks:
            if not valid() or offline:
                break
            raw = get('/3/'+('movie' if kind=='movie' else 'tv')+'/'+n+'?language=he-IL')
            item = image_info(raw,kind,n,True)
            if not item or not valid():
                continue
            keep = ('id','name','title','poster_path','backdrop_path','adult','release_date',
                    'first_air_date','imdb_id','last_episode_to_air')
            history[kind+n] = dict({k:raw[k] for k in keep if k in raw},at=now)
            apply(item,raw)
            enqueue()
            emit()
    if not pool and not fallback and valid():
        raw = state.get('discover')
        if not isinstance(raw,dict) or not fresh(raw.get('at'),now,6*3600):
            if can_fetch and not offline:
                batch = []
                for kind in ('movie','tvshow'):
                    data = get(catalog22.route(kind,0,0,1))
                    hits = data.get('results')
                    if isinstance(hits,list):
                        batch.extend(dict(x,group=kind) for x in hits[:6] if isinstance(x,dict))
                    if offline:
                        break
                if batch:
                    keys = ('id','name','title','poster_path','backdrop_path','adult','group','release_date','first_air_date')
                    raw = dict(at=now, items=[{k:x.get(k) for k in keys} for x in batch])
                    state['discover'] = raw
        if isinstance(raw,dict) and isinstance(raw.get('items'),list):
            for info in raw['items'][:12]:
                if not isinstance(info,dict):
                    continue
                kind = info.get('group')
                n = str(cal.number(info.get('id')))
                if kind in ('movie','tvshow') and n!='0' and not hidden(ctx,kind,n):
                    item = image_info(info,kind,n,True)
                    if item:
                        fallback.append(dict(item,tag='פופולרי',source='catalog'))
    if not pool and not fallback and valid():
        # Offline, first visit. Never invent a weekly rank or a subtitle match.
        for k,n,name in [('movie','771','שכחו אותי בבית'),('tvshow','1418','המפץ הגדול'),
                         ('movie','157336','בין כוכבים'),('tvshow','153312','טולסה קינג'),('movie','438631','חולית')]:
            if not hidden(ctx,k,n):
                fallback.append(dict(kind=k,num=n,title=name,he='',tag='הצעה',source='starter'))
    if valid() and (attempted or pending):
        keys = [k for k in history if isinstance(history[k],dict) and fresh(history[k].get('at'),now,7*DAY)]
        state['records'] = {k:history[k] for k in keys[-120:]}
        state['jobs'] = jobs
        if attempted:
            state['attempt'] = now
        u.save(path,state)
    emit()
    # Only re-read after the service has actually replaced the availability cache.
    last = ctx['mtime']
    for _ in range(20):
        if not pending or not valid() or pause(.5):
            break
        try:
            stamp = (u.subs/'he_avail_cache.json').stat().st_mtime_ns
        except OSError:
            continue
        if stamp==last:
            continue
        last = stamp
        cache = evidence43.profile_info(u.subs)
        for n in list(pending):
            match(n)
            entry = cache.get(n+':movie:0:0:he')
            if isinstance(entry,dict) and fresh(entry.get('ts'),time.time(),3600):
                pending.discard(n)
        emit()
    emit(True)
