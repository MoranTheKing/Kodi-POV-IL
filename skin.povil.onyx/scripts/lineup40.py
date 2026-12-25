"""Profile-local TV calendar. Read only on demand, no service calls or saved history."""
import datetime as dt
import evidence43
import json
import re
import time
from pathlib import Path

from studio_core21 import availability, digest, load, rows, tmdb_art

DAY = dt.timedelta(days=1)
MAX_SHOWS = 240
MAX_EPISODES = 600
NAMES = {'onyx': 'חדר ההמתנה', 'fav': 'מועדפים', 'progress': 'המשך צפייה', 'trakt': 'Trakt', 'mdbl': 'MDBList'}


def number(value, limit=999999999):
    text = str(value)
    return int(text) if re.fullmatch(r'[1-9][0-9]{0,8}', text) and int(text) <= limit else 0


def text(value):
    if not isinstance(value, str):
        return ''
    # Provider text is a label, not a skin expression.
    value = re.sub(r'\[/?(?:COLOR[^]]*|B|I|CR|LIGHT|UPPERCASE|LOWERCASE|CAPITALIZE)\]', ' ', value[:300], flags=re.I)
    return ' '.join(re.sub(r'[\[\]$\x00-\x1f\u202a-\u202e\u2066-\u2069]', ' ', value[:300]).split())[:160]


def decode(data):
    try:
        return json.loads(data)
    except (ValueError, TypeError, RecursionError, UnicodeError):
        return None


def as_date(value):
    """Date-only releases stay on their calendar date. Timestamps use device local time."""
    if not isinstance(value, str) or not re.match(r'^\d{4}-\d{2}-\d{2}(?:$|[T ])', value):
        return None
    try:
        if len(value) == 10:
            return dt.date.fromisoformat(value)
        stamp = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
        return (stamp.astimezone() if stamp.tzinfo else stamp).date()
    except (ValueError, OverflowError, OSError):
        return None


def external_id(service, record):
    if service == 'trakt':
        show = record.get('show')
        ids = show.get('ids') if isinstance(show, dict) else None
        return ids.get('tmdb') if isinstance(ids, dict) else None
    return record.get('tmdb_id') or record.get('id')


def external_rows(base, service, today):
    """POV stores the two providers' calendars in different shapes, scoped to this profile."""
    if service not in ('trakt', 'mdbl'):
        return
    db, table = base / (service+'cache.db'), service+'_data'
    prefix = service+'_get_my_calendar_'
    # Newest start date first. Discard old calendars before decoding their JSON.
    keys = rows(db, "SELECT id FROM "+table+" WHERE id GLOB ? ORDER BY id DESC LIMIT 40",
                (prefix+'[0-9]*',))
    names = []
    for key, in keys:
        start = as_date(key[len(prefix):len(prefix)+10])
        if start and -32 <= (start-today).days <= 6:
            names.append(key)
    names = names[:4] + (['trakt_watchlist_tvshow', 'trakt_favorites_tvshow']
                         if service == 'trakt' else ['mdbl_watchlist'])
    for name in names:
        batch = rows(db, 'SELECT data FROM '+table+' WHERE id=? AND length(data)<=1200000', (name,))
        if not batch:
            continue
        data = decode(batch[0][0])
        calendar = name.startswith(prefix)
        if service == 'mdbl' and not calendar:
            data = data.get('shows') if isinstance(data, dict) else None
        if not isinstance(data, list):
            continue
        for item in data[:1500]:
            if not isinstance(item, dict):
                continue
            title = item.get('title') or re.sub(r'\s+s\d+\s*e\d+\s*$', '', text(item.get('sort_title')), flags=re.I)
            yield external_id(service, item), title, item if calendar else None


def kodi_shows(profile):
    """Accept only direct series links, never evaluate Kodi commands from the XML."""
    import xml.etree.ElementTree as ET
    from urllib.parse import parse_qs
    try:
        file = profile / 'favourites.xml'
        if file.is_symlink() or not file.is_file() or file.stat().st_size > 600000:
            return
        data = file.read_bytes()
        if b'<!' in data or b'\0' in data:
            return
        doc = ET.fromstring(data)
    except (OSError, ET.ParseError, ValueError, LookupError):
        return
    for node in doc.findall('favourite')[:600]:
        url = re.fullmatch(r'ActivateWindow\((?:Videos|10025),\s*"?plugin://plugin\.video\.pov/\?([^"\s,()]{1,1200})"?(?:,\s*return)?\)',
                           (node.text or '').strip(), re.I)
        if not url:
            continue
        query = parse_qs(url.group(1))
        ids = query.get('tmdb_id', [])
        # a first season opens straight on its episodes: just the series people wait for
        whole = query.get('mode') in (['build_season_list'], ['smart_play_media']) or (
            query.get('mode') == ['build_episode_list'] and query.get('season') == ['all'])
        if whole and len(ids) == 1:
            yield ids[0], node.get('name')


def requests_from_board(base):
    folder=Path(base).parent/'skin.povil.onyx'
    pending=load(folder/'screen43.json',96000).get('wait')
    if not isinstance(pending,dict) or not pending:return {}
    data=load(folder/'choices46.json',2400000)
    return {k:data[k] for k in list(pending)[:50] if re.fullmatch(r'(movie|tvshow):[1-9][0-9]{0,8}',k)
            and isinstance(pending[k],dict) and isinstance(data.get(k),dict) and text(data[k].get('title'))}

def movie_sources(base):
    board={k.split(':')[1]:v for k,v in requests_from_board(base).items() if k.startswith('movie:')}
    names=list(rows(base/'watched.db', "SELECT tmdb_id,title FROM favorites WHERE db_type='movie' ORDER BY rowid DESC LIMIT 180"))
    existing={str(n) for n,_ in names}
    names.extend((n,v['title']) for n,v in board.items() if n not in existing)
    return board,names,existing

def build(base, subtitle_dir, services=(), hidden=(), today=None, now=None, cache=None):
    today = today or dt.date.today()
    now = time.time() if now is None else now
    base = Path(base)
    sources = tuple(k for k in ('trakt','mdbl') if k in services)
    hidden = set(hidden)
    shows, events, seen = {}, {}, set()
    moved = {}
    result = dict(today=today, limited=False, shows=[], events=[], services=sources)

    def add(ident, name, source):
        ident = number(ident)
        if not ident or digest(('series',str(ident))) in hidden:
            return None
        if ident not in shows:
            if len(shows) >= MAX_SHOWS:
                result['limited'] = True
                return None
            shows[ident] = dict(num=str(ident), title='', poster='', bg='', origin=[], blocked=False)
        show = shows[ident]
        if source not in show['origin']:
            show['origin'].append(source)
        if not show['title']:
            show['title'] = text(name)
        return ident

    def episode(ident, season, ep, when, priority):
        season, ep = number(season,999), number(ep,9999)
        if not ident or not season or not ep or not when:
            return
        key = (ident,season,ep)
        inside = -7 <= (when-today).days <= 6
        current = events.get(key)
        if key in seen or moved.get(key, -1) >= priority or (current and current['priority'] >= priority):
            return
        if not inside:
            # A corrected date outside this window supersedes a stale premiere.
            if priority > 0 and (current or when > today):
                events.pop(key, None)
                moved[key] = priority
            return
        if not current and len(events) >= MAX_EPISODES:
            result['limited'] = True
            return
        events[key] = dict(season=season,episode=ep,day=when,priority=priority)

    local = base/'watched.db'
    for n,title in rows(local, "SELECT tmdb_id,title FROM favorites WHERE db_type IN ('tvshow','show') ORDER BY rowid DESC LIMIT 241"):
        add(n,title,'fav')
    for n,title in kodi_shows(base.parent.parent):
        add(n,title,'fav')
    histories = [(local,'progress')] + [(base/(s+'cache.db'),s) for s in sources]
    for db,source in histories:
        for n, in rows(db,"SELECT DISTINCT media_id FROM progress WHERE db_type IN ('episode','tvshow') ORDER BY last_played DESC LIMIT 180"):
            add(n,'',source)
    for source in sources:
        for n,title,ev in external_rows(base,source,today):
            date = as_date(ev.get('first_aired')) if ev else None
            if ev and (not date or (not -7 <= (date-today).days <= 6 and number(n) not in shows)):
                continue
            ident = add(n,title,source)
            if ev:
                episode(ident,ev.get('season'),ev.get('episode'),date,5 if 'T' in ev['first_aired'] else 3)
    for db,source in histories:
        for n, in rows(db,"SELECT media_id FROM watched_status WHERE db_type IN ('episode','tvshow') GROUP BY media_id ORDER BY MAX(last_played) DESC LIMIT 120"):
            add(n,'',source)
    for k,d in requests_from_board(base).items():
        if not k.startswith('tvshow:'):continue
        n=add(k.split(':')[1],d['title'],'onyx')
        if not n:continue
        shows[n].update(poster=tmdb_art(d.get('poster')),bg=tmdb_art(d.get('bg')))
        for item in d.get('dates',[])[:2] if isinstance(d.get('dates'),list) else []:
            if isinstance(item,list) and len(item)==3:
                episode(n,item[0],item[1],as_date(item[2]),1)
    if not shows:
        return result
    ids = [str(n) for n in shows]
    marks = ','.join('?' for _ in ids)
    for db,_ in histories:
        sql = "SELECT media_id,season,episode FROM watched_status WHERE db_type IN ('episode','tvshow') AND media_id IN ("+marks+") ORDER BY last_played DESC LIMIT 16000"
        records = rows(db,sql,ids)
        if len(records) >= 16000:
            result['limited'] = True
        for n,s,e in records:
            seen.add((number(n),number(s),number(e)))

    meta = base/'metacache.db'
    remaining = 12500000
    seasons = []
    for start in range(0,len(ids),12):
        if remaining <= 0:
            result['limited'] = True
            break
        chunk = ids[start:start+12]
        sql = "SELECT tmdb_id,meta,expires FROM metadata WHERE db_type='tvshow' AND length(meta)<=620000 AND tmdb_id IN ("+','.join('?' for _ in chunk)+')'
        for n,raw,expires in rows(meta,sql,chunk):
            ident = number(n)
            info = decode(raw)
            if ident not in shows or not isinstance(info,dict) or number(info.get('tmdb_id')) != ident:
                continue
            remaining -= len(raw)
            show = shows[ident]
            if info.get('adult'):
                show['blocked'] = True
                continue
            show['title'] = text(info.get('tvshowtitle')) or text(info.get('title')) or show['title']
            show['poster'] = tmdb_art(info.get('poster')) or show['poster']
            show['bg'] = tmdb_art(info.get('fanart')) or show['bg']
            extra = info.get('extra_info')
            priority = 2 if isinstance(expires,(float,int)) and expires>=now else 1
            if isinstance(extra,dict):
                for k in ('last_episode_to_air','next_episode_to_air'):
                    rec = extra.get(k)
                    if not isinstance(rec,dict) or (rec.get('show_id') and number(rec['show_id'])!=ident):
                        continue
                    episode(ident,rec.get('season_number'),rec.get('episode_number'),as_date(rec.get('air_date')),priority)
            # A premiere is date evidence for episode 1 only.
            season_data = info.get('season_data')
            if not isinstance(season_data,list):
                continue
            candidates=[]
            for rec in season_data[:160]:
                if not isinstance(rec,dict):
                    continue
                day = as_date(rec.get('air_date'))
                s = number(rec.get('season_number'),999)
                if not s or not day or day>today+6*DAY:
                    continue
                episode(ident,s,1,day,0)
                if day>=today-730*DAY:
                    candidates.append((day,s))
            for _,s in sorted(candidates,reverse=True)[:2]:
                seasons.append(str(ident)+'_'+str(s))
    for start in range(0,len(seasons),8):
        if remaining<=0:
            result['limited'] = True
            break
        chunk = seasons[start:start+8]
        sql = 'SELECT tmdb_id,meta,expires FROM season_metadata WHERE length(meta)<=640000 AND tmdb_id IN ('+','.join('?' for _ in chunk)+')'
        for key,raw,expires in rows(meta,sql,chunk):
            ident,season=map(int,key.split('_'))
            items=decode(raw)
            if not isinstance(items,list):
                continue
            remaining-=len(raw)
            for rec in items[:400]:
                if not isinstance(rec,dict) or number(rec.get('season'))!=season:
                    continue
                episode(ident,season,rec.get('episode'),as_date(rec.get('premiered')),4 if isinstance(expires,(float,int)) and expires>=now else 1)
    result['tracked'] = [str(n) for n,v in shows.items() if not v['blocked']]
    valid = {n:v for n,v in shows.items() if not v['blocked'] and v['title']}
    result['shows'] = sorted(valid.values(),key=lambda d:(('fav' not in d['origin']),d['title'].casefold()))
    if cache is None:
        cache = evidence43.profile_info(subtitle_dir,now) if events else {}
    if events and any(k.startswith('tt') for k in cache):
        from types import SimpleNamespace
        evidence43.mapped(SimpleNamespace(pov=base),[dict(num=str(n),kind='tvshow') for n in valid],cache)
    for key,record in events.items():
        ident,s,e=key
        if key in seen or ident not in valid:
            continue
        he=availability(cache,str(ident),s,e,now=now)
        result['events'].append(dict(valid[ident],he=he,**record))
    result['events'].sort(key=lambda d:(d['day'],d['title'].casefold(),d['season'],d['episode']))
    return result
