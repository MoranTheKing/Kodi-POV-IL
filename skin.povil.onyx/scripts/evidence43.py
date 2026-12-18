"""Profile-local Hebrew availability. Never send a title, viewing history, or a pool token."""
import datetime as dt
import json
import os
import re
import threading
import time
from studio_core21 import load, rows, availability

DAY = 86400
FILE = 'he-index43.json'


def valid_id(x):
    return bool(re.fullmatch('tt[0-9]{5,11}', str(x)))


def media(num, s=0, e=0):
    return '%s:%s:%d:%d:he' % (num, 'episode' if e else 'movie', s, e)


def info(u):
    # This sidecar holds positive observations, never overrides the subtitle service.
    now = time.time()
    data = load(u.subs/'he_avail_cache.json', 10_000_000)
    # The matching service stores the pool's human-only names separately from AI variants.
    snapshots=load(u.subs/'he_pool_raw.json',2_500_000)
    for k,rec in snapshots.items():
        if not isinstance(rec,dict) or not isinstance(rec.get('data'),dict):continue
        ts=rec.get('ts')
        if not isinstance(ts,(float,int)) or not 0<=now-ts<=DAY:continue
        clean=rec['data']
        names=clean.get('names')
        if not isinstance(names,list) or not any(isinstance(v,str) and v.strip() for v in names):continue
        existing=data.get(k)
        if not isinstance(existing,dict) or not availability(data,*parts(k)):
            data[k]=dict(ts=ts,names=names,ttl=DAY)
        data[k]['human']=True
    extra = load(u.store/FILE, 320_000)
    for k, stamp in extra.get('found', {}).items() if isinstance(extra.get('found'), dict) else ():
        if type(stamp) not in (int,float) or not 0 <= now-stamp <= 3*DAY:
            continue
        old=data.get(k)
        if isinstance(old,dict) and isinstance(old.get('ts'),(int,float)) and old['ts']>stamp:continue
        if not availability(data, *parts(k)):
            data[k] = dict(ts=stamp, ttl=3*DAY, names=['wizdom'])
    return data


def parts(k):
    m = re.fullmatch(r'([0-9]{1,10}|tt[0-9]{5,11}):(movie|episode):(\d{1,3}):(\d{1,4}):he', k)
    if not m:return ('0',0,0)
    return m[1], int(m[3]), int(m[4])


def aliases(cache, imdb, kind=None):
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
        if k != key and not availability(cache,num,s,e) and availability({media('1',s,e):d},'1',s,e):
            cache[k]=d
    return cache


def mapped(u, candidates):
    cache=info(u)
    ids = list(dict.fromkeys(str(x.get('num')) for x in candidates if x.get('num')))[:260]
    db = u.pov/'metacache.db'
    links={'movie':{},'tvshow':{}}
    for pos in range(0,len(ids),60):
        nums=ids[pos:pos+60]
        for kind,n,i in rows(db,'SELECT db_type,tmdb_id,imdb_id FROM metadata WHERE tmdb_id in ('+','.join('?'*len(nums))+')',nums):
            if kind in links and valid_id(i):links[kind][str(n)]=i
    for kind,ids in links.items():aliases(cache,ids,kind)
    return cache


def tv_label(cache,num):
    first=availability(cache,num,1,1)
    if first:return 'פרק ראשון  ·  '+first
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


def provider(imdb,s,e):
    # Same public source and user agent as the installed subtitle provider.
    # One explicit check, no retries, credentials, redirect to pools or translation.
    from urllib import request,parse
    if not valid_id(imdb) or not 0<=s<=999 or not 0<=e<=9999:return False
    q=dict(imdb=imdb)
    if e:q.update(season='%02d'%s,episode='%02d'%e)
    req=request.Request('https://wizdom.xyz/api/search?action=by_id&'+parse.urlencode(q),
                        headers={'User-Agent':'KodiPOVIL-AISubs/he-match'})
    with request.urlopen(req,timeout=3) as response:
        b=response.read(360001)
    if len(b)>360000:return False
    items=json.loads(b)
    if not isinstance(items,list):return False
    return any(isinstance(r,dict) and isinstance(r.get('versioname'),str) and r['versioname'].strip()
               and str(r.get('imdb') or imdb)==imdb and
               (not e or (int(r.get('season') or s)==s and int(r.get('episode') or e)==e)) for r in items)


def check(u, tasks, active, send, lookup=provider, maximum=8):
    """One screen at a time across Kodi interpreters. Cache attempts even if closed during I/O."""
    if not active() or not u.allowed():return
    u.store.mkdir(exist_ok=True, parents=True)
    path=u.store/FILE
    lock=path.with_suffix('.lock')
    try:
        if lock.exists() and time.time()-lock.stat().st_mtime>120:lock.unlink()
        lock.touch(exist_ok=False)
    except OSError:return
    try:
        raw=load(path,320_000)
        now=time.time()
        def recent(name,ttl):
            ds=raw.get(name)
            return {k:t for k,t in ds.items() if type(t) in (float,int) and 0<=now-t<ttl} if isinstance(ds,dict) else {}
        done=recent('done',6*3600)
        yes=recent('found',3*DAY)
        left=min(maximum,24-sum(now-t<3600 for t in done.values()))
        calls=found=errors=0
        for num,imdb,s,e in tasks:
            if not active() or not u.allowed() or calls>=left or errors>=2:break
            k=media(num,s,e)
            if k in done or k in yes or not valid_id(imdb) or not re.fullmatch('[0-9]{1,10}',num):continue
            calls+=1
            done[k]=time.time()
            if not u.save(path,dict(done=done,found=yes)):break
            try:
                ok=lookup(imdb,s,e)
                errors=0
            except Exception:
                errors+=1
                ok=False
            if not u.allowed():break
            if ok:
                found+=1
                yes[k]=time.time()
                u.save(path,dict(done=done,found=yes))
            if not active():return
            send(k,ok,calls,found,False)
            if calls<left:time.sleep(.16)
        if active():send('',False,calls,found,True)
    finally:
        try:lock.unlink()
        except OSError:pass
