"""Profile-local Hebrew evidence. Explicit checks use public media IDs, never playback records."""
import json
import re
import time
from studio_core21 import load, rows, availability

DAY = 86400
FILE = 'he-index43.json'


def valid_id(x):
    return bool(re.fullmatch('tt[0-9]{5,11}', str(x)))


def media(num, s=0, e=0):
    return '%s:%s:%d:%d:he' % (num, 'episode' if e else 'movie', s, e)


def info(u,now=None):
    # This sidecar holds positive observations, never overrides the subtitle service.
    now = time.time() if now is None else now
    data = load(u.subs/'he_avail_cache.json', 10_000_000)
    # The matching service stores the pool's human-only names separately from AI variants.
    snapshots=load(u.subs/'he_pool_raw.json',2_500_000)
    for k,rec in snapshots.items():
        if not isinstance(rec,dict) or not isinstance(rec.get('data'),dict):continue
        ts=rec.get('ts')
        if not isinstance(ts,(float,int)) or not 0<=now-ts<=DAY:continue
        clean=rec['data']
        if clean.get('_ok') is False or parts(k)[0]=='0':continue
        def valid(field):
            values=clean.get(field)
            return [v for v in values if isinstance(v,str) and v.strip()] if isinstance(values,list) else []
        human=valid('names')
        fields=dict(names=human+valid('ktuvit'),embedded=valid('embedded'),sync_rel=valid('sync_rel'))
        if not any(fields.values()):continue
        if not availability(data,*parts(k),now=now):
            data[k]=dict(ts=ts,ttl=DAY)
        for field,values in fields.items():
            if values and not data[k].get(field):data[k][field]=values
        if human:data[k]['human']=True
    extra = load(u.store/FILE, 320_000)
    for k, stamp in extra.get('found', {}).items() if isinstance(extra.get('found'), dict) else ():
        if type(stamp) not in (int,float) or not 0 <= now-stamp <= 3*DAY:
            continue
        if parts(k)[0]!='0' and not availability(data, *parts(k),now=now):
            data[k] = dict(ts=stamp, ttl=3*DAY, names=['wizdom'])
    # Normalise padded TMDb keys even when the title has no IMDb or POV row.
    return aliases(data,{},now=now)


def parts(k):
    m = re.fullmatch(r'([0-9]{1,10}|tt[0-9]{5,11}):(movie|episode):(\d{1,3}):(\d{1,4}):he', k)
    if not m or (m[2]=='episode')!=bool(int(m[4])) or (m[2]=='movie' and int(m[3])):return ('0',0,0)
    return m[1], int(m[3]), int(m[4])


def aliases(cache, imdb, kind=None, now=None):
    """Index once, including the provider's IMDb-only and zero-padded episode keys."""
    reverse = {v:k for k,v in imdb.items() if valid_id(v)}
    for key,d in list(cache.items()):
        num,s,e = parts(key)
        if num=='0' or not isinstance(d,dict):continue
        if kind and (kind=='movie')==bool(e):continue
        if num.startswith('tt'):
            num = reverse.get(num,'')
            if not num:continue
        k = media(num,s,e)
        if k == key or not availability({media('1',s,e):d},'1',s,e,now=now):continue
        if not availability(cache,num,s,e,now=now):
            cache[k]=d
        else:
            for field in ('human','names','embedded','sync_rel'):
                if d.get(field) and not cache[k].get(field):cache[k][field]=d[field]
    return cache


def profile_info(subs, now=None):
    from pathlib import Path
    from types import SimpleNamespace
    base=Path(subs)
    return info(SimpleNamespace(subs=base,store=base.parent/'skin.povil.onyx'),now)


def id_links(u, candidates):
    """POV joins and explicit catalogue IDs. A movie and a series may share a TMDb number."""
    links={'movie':{},'tvshow':{}}
    ids=list(dict.fromkeys(str(x['num']) for x in candidates if x.get('num')))[:260]
    for pos in range(0,len(ids),60):
        nums=ids[pos:pos+60]
        for kind,n,i in rows(u.pov/'metacache.db','SELECT db_type,tmdb_id,imdb_id FROM metadata WHERE tmdb_id in ('+','.join('?'*len(nums))+')',nums):
            if kind in links and valid_id(i):links[kind][str(n)]=i
    for d in candidates:
        ident=d.get('imdb') or d.get('imdb_id')
        if d.get('kind') in links and valid_id(ident):
            links[d['kind']][str(d['num'])]=ident
    return links


def mapped(u,candidates,cache=None):
    if cache is None:cache=info(u)
    if any(k.startswith('tt') for k in cache):
        for kind,ids in id_links(u,candidates).items():aliases(cache,ids,kind)
    # Avoid re-scanning every cached episode for every catalogue title on slower devices.
    episodes={}
    for k in cache:
        if ':episode:' not in k:continue
        n,s,e=parts(k)
        if s and e and availability(cache,n,s,e):
            episodes[n]=min((s,e),episodes.get(n,(s,e)))
    cache['_first_observed']=episodes
    return cache


def tv_label(cache,num):
    first=availability(cache,num,1,1)
    if first:return 'פרק ראשון  ·  '+first
    if isinstance(cache.get('_first_observed'),dict):
        match=cache['_first_observed'].get(num)
        if match and availability(cache,num,*match):return 'עברית נמצאה בעונה %d, פרק %d'%match
        return ''
    for k in cache:
        if k.startswith(num+':episode:'):
            _,s,e=parts(k)
            if s>0 and e>0 and availability(cache,num,s,e):
                return 'עברית נמצאה בעונה %d, פרק %d' % (s,e)
    return ''


def inspect(c,d):
    n=d['num']
    if d['kind']=='tvshow':return tv_label(c,n)
    return availability(c,n,int(d.get('season') or 0),int(d.get('episode') or 0))


def _releases(imdb,s,e):
    from urllib import request,parse
    if not valid_id(imdb) or not 0<=s<=999 or not 0<=e<=9999:return []
    q=dict(imdb=imdb)
    if s:q.update(season='%02d'%s)
    if e:q.update(episode='%02d'%e)
    req=request.Request('https://wizdom.xyz/api/search?action=by_id&'+parse.urlencode(q),
                        headers={'User-Agent':'KodiPOVIL-AISubs/he-match'})
    with request.urlopen(req,timeout=3) as response:
        b=response.read(360001)
    if len(b)>360000:raise ValueError('Oversized result')
    items=json.loads(b)
    if not isinstance(items,list):raise ValueError('Unexpected result')
    for row in items:
        if not isinstance(row,dict) or str(row.get('imdb') or imdb)!=imdb:continue
        name=row.get('versioname')
        if not isinstance(name,str) or not name.strip():continue
        try:
            if s and int(row.get('season') or s)!=s or e and int(row.get('episode') or e)!=e:continue
        except (TypeError,ValueError):continue
        yield name[:500]


def provider(imdb,s,e):
    return any(_releases(imdb,s,e))


def _episode_pairs(imdb,s):
    """No inference from list position, bare numbers or season packs."""
    hits=set()
    for name in _releases(imdb,s,0):
        tags=re.findall(r'(?i)(?<![A-Za-z0-9])S(\d{1,3})[ ._-]?E(\d{1,4})(?!\d)',name)
        if len(tags)!=1:continue
        season,ep=map(int,tags[0])
        if not season or not ep or s and season!=s:continue
        if re.search(r'(?i)E\d{1,4}(?:[ ._-]*E\d|[-+]\d{1,3}\b)|\b(?:complete|pack)\b',name):continue
        hits.add((season,ep))
    return hits


def season_hits(imdb,s):
    return {ep for _,ep in _episode_pairs(imdb,s)}


def series_hits(imdb):
    # For the broad filter a single catalogue reply covers all seasons.
    # Retain only explicit episode evidence and bound long-running shows.
    pairs=sorted(_episode_pairs(imdb,0))
    return set(pairs[:32]+pairs[-32:])


def check(u,tasks,active,send,lookup=provider,maximum=8,season_lookup=None,resolve=None,series_lookup=None,seasons=False):
    """Only on an explicit check or Hebrew filter. Bound calls across all dialogs in this profile."""
    if not active() or not u.allowed():return
    u.store.mkdir(exist_ok=True,parents=True)
    path=u.store/FILE
    lock=path.with_suffix('.lock')
    try:
        if lock.exists() and time.time()-lock.stat().st_mtime>120:lock.unlink()
        lock.touch(exist_ok=False)
    except OSError:return 'busy'
    try:
        raw=load(path,320_000)
        now=time.time()
        def recent(name,ttl):
            ds=raw.get(name)
            return {k:t for k,t in ds.items() if type(t) in (float,int) and 0<=now-t<ttl} if isinstance(ds,dict) else {}
        done=recent('done',6*3600)
        yes=recent('found',3*DAY)
        errors=recent('errors',120)
        history=raw.get('calls')
        ledger=[v for v in (history if isinstance(history,list) else list(done.values())) if type(v) in (int,float) and 0<=now-v<3600]
        left=max(0,min(maximum,24-len(ledger)))
        calls=found=failures=0
        resolved={}
        def save():
            if len(yes)>1600:
                for key in sorted(yes,key=yes.get)[:-1600]:yes.pop(key)
            return u.allowed() and u.save(path,dict(done=done,found=yes,errors=errors,calls=ledger))
        def current():
            return active() and u.allowed()
        def reserve():
            nonlocal calls
            if calls>=left or failures>=2 or not current():return False
            calls+=1
            ledger.append(time.time())
            return save()
        for num,imdb,s,e in tasks:
            if not current() or calls>=left or failures>=2:break
            if not re.fullmatch('[1-9][0-9]{0,9}',str(num)) or type(s)!=int or type(e)!=int:continue
            if not (s==e==0 or 1<=s<=999 and 1<=e<=9999):continue
            k=media(num,s,e)
            broad=bool(e and series_lookup)
            season_key='season:%s:%d'%(num,s)
            probe=season_key if seasons else 'series:'+str(num) if broad else k
            if probe in done or (not seasons and k in yes) or probe in errors:continue
            ident=(str(num),bool(e))
            if not valid_id(imdb) and resolve:
                if ident not in resolved:
                    if not reserve():break
                    try:resolved[ident]=resolve(*ident)
                    except Exception:
                        failures+=1
                        errors[probe]=time.time()
                        resolved[ident]=''
                        save()
                imdb=resolved[ident]
            if not valid_id(imdb):continue
            if broad:
                if not reserve():break
                try:
                    hits=series_lookup(imdb)
                    done[probe]=time.time()
                    for season,episode in hits:
                        yes[media(num,season,episode)]=time.time()
                    found+=int(bool(hits))
                    failures=0
                except Exception:
                    errors[probe]=time.time()
                    failures+=1
                    hits=set()
                if not save() or not current():return
                send(k,k in yes,calls,found,False)
                if calls<left:time.sleep(.16)
                continue
            if e and season_lookup and season_key not in done and season_key not in errors and (seasons or calls+1<left):
                if not reserve():break
                try:
                    hits=season_lookup(imdb,s)
                    done[season_key]=time.time()
                    for n in sorted(hits)[:300]:
                        title=media(num,s,n)
                        if title not in yes:
                            yes[title]=time.time()
                            found+=1
                    failures=0
                except Exception:
                    errors[season_key]=time.time()
                    failures+=1
                if not save() or not current():return
                send(k,k in yes,calls,found,False)
                if seasons:
                    if calls<left:time.sleep(.16)
                    continue
                if k in yes:continue
            if seasons or not reserve():break
            try:
                ok=lookup(imdb,s,e)
                failures=0
                done[k]=time.time()
            except Exception:
                errors[k]=time.time()
                failures+=1
                ok=False
            if ok:
                found+=1
                yes[k]=time.time()
            if not save() or not current():return
            send(k,ok,calls,found,False)
            if calls<left:time.sleep(.16)
        if current():
            send('',False,calls,found,True)
            if not tasks:return 'known'
            if failures and not found:return 'offline'
            if not left or (len(ledger)>=24 and not found):return 'limit'
            if not calls:return 'recent'
            return 'found' if found else 'unknown'
    finally:
        try:lock.unlink()
        except OSError:pass


def status(code):
    return {'busy':'בדיקת עברית כבר פועלת',
            'limit':'הגעתם למגבלת הבדיקות לשעה. המידע השמור עדיין זמין.',
            'offline':'מקור הכתוביות לא ענה. נסו שוב בעוד כמה דקות.',
            'recent':'הכותרים האלה נבדקו לאחרונה',
            'known':'המידע השמור כבר מוצג',
            'unknown':'עדיין אין התאמה ב־Wizdom. ייתכנו כתוביות במקורות נוספים.'}.get(code,'')


def verify(u,tasks,active,send,maximum=8,series=False,seasons=False):
    reader=None
    def resolve(n,tv):
        nonlocal reader
        if reader is None:
            import catalog22
            reader=catalog22.provider(u)
        if not active() or not u.allowed():return ''
        data=reader('/3/'+('tv' if tv else 'movie')+'/'+n+'/external_ids')
        return data.get('imdb_id') if isinstance(data,dict) and str(data.get('id'))==n else ''
    return check(u,tasks,active,send,maximum=maximum,season_lookup=season_hits,resolve=resolve,
                 series_lookup=series_hits if series else None,seasons=seasons)
