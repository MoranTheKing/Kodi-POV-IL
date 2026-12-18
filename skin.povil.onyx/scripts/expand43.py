"""Metadata expansion only on explicit user request. Never queries a subtitle pool."""
import time
import re
from studio_core21 import load,seconds
import catalog22
import rooms43 as board
FILE='metadata43.json'
def stored(u):
    obj=load(u.store/FILE,1_800_000)
    return {k:d for k,d in obj.items() if isinstance(d,dict) and type(d.get('at')) in (int,float)
            and 0<=time.time()-d['at']<7*86400 and d.get('kind') in ('movie','tvshow')
            and isinstance(d.get('num'),str) and re.fullmatch('[1-9][0-9]{0,8}',d['num']) and board.key(d)==k}

def expand(u,visible,valid,kind='tvshow',page=1,force=False,clips=False):
    if not valid() or kind not in ('movie','tvshow') or not 1<=page<=20:return {}
    data=stored(u)
    reader=catalog22.provider(u)
    today=catalog22.today()
    tv=kind=='tvshow'
    slug='tv' if tv else 'movie'
    candidates=[]
    if not visible:
        raw=reader(catalog22.route(kind,0,0,page))
        if not isinstance(raw,dict) or not valid():return {}
        for hit in raw.get('results',[])[:20]:
            row=catalog22.clean(hit,kind,0,0,None,False)
            if row:candidates.append(row)
    else:candidates=visible
    for row in candidates[:12]:
        if not valid():break
        n=row.get('num','')
        if row.get('kind')!=kind or not re.fullmatch('[1-9][0-9]{0,8}',n):continue
        key=kind+':'+n
        if not force and key in data and time.time()-data[key]['at']<43200:continue
        raw=reader('/3/'+slug+'/'+n+'?language=he-IL&append_to_response=external_ids,videos')
        if not isinstance(raw,dict) or str(raw.get('id'))!=n or raw.get('adult') or not valid():continue
        ext=raw.get('external_ids') or {}
        info=dict(raw,tmdb_id=n,imdb_id=raw.get('imdb_id') or ext.get('imdb_id'),tvdb_id=ext.get('tvdb_id'),
             genre=[v.get('name','')for v in raw.get('genres',[])if isinstance(v,dict)],
             poster=catalog22.picture(raw.get('poster_path'),'w342'),fanart=catalog22.picture(raw.get('backdrop_path'),'w780'),
             total_seasons=max([seconds(z.get('season_number'))for z in raw.get('seasons',[]) if isinstance(z,dict)]+[seconds(raw.get('number_of_seasons'))]))
        if tv:
            last=raw.get('last_episode_to_air') or {}
            if last.get('air_date','z')<=today and last.get('season_number'):
                info['total_aired_eps']=sum(seconds(d.get('episode_count')) for d in raw.get('seasons',[]) if 0<seconds(d.get('season_number'))<seconds(last['season_number']))+seconds(last.get('episode_number'))
            info['runtime']=next(iter(raw.get('episode_run_time')or []),None)
        videos=(raw.get('videos') or {}).get('results',[])
        if clips and valid() and not any(z.get('type')=='Trailer' and z.get('site')=='YouTube' for z in videos):
            videos=(reader('/3/'+slug+'/'+n+'/videos?language=en-US') or {}).get('results',[])
        for clip in videos:
            if clip.get('site')=='YouTube' and clip.get('type')=='Trailer' and re.fullmatch('[a-zA-Z0-9_-]{11}',clip.get('key') or ''):
                info['trailer']='plugin://plugin.video.youtube/play/?video_id='+clip['key'];break
        z=board.card(info,kind,n,today,'TMDB')
        if z:
            z.update(at=time.time(),rank=0,avg=0,seen=False,favorite=False)
            data[key]=z
    if valid():
        data=dict(sorted(data.items(),key=lambda it:it[1]['at'])[-140:])
        u.save(u.store/FILE,data)
    return data

# Keep only catalogue metadata for explicit choices. Never store queries or playback URLs.
LIBRARY='choices46.json'
def links(state):
    result=set()
    for name in ('saved','wait','mix'):
        rows=state.get(name)
        if isinstance(rows,(list,dict)):
            result.update(k for k in list(rows)[:50] if isinstance(k,str) and re.fullmatch('(movie|tvshow):[1-9][0-9]{0,8}',k))
    return result

def restored(u,needed):
    if not needed:return {}
    out={}
    for k,v in load(u.store/LIBRARY,2400000).items():
        if k not in needed or not isinstance(v,dict):continue
        kind,n=k.split(':')
        try:
            if not isinstance(v.get('seasons'),list) or not isinstance(v.get('genres'),list):continue
            raw=dict(v,genre=v['genres'],original_title=v.get('original'),total_seasons=v.get('announced'),
                     status='ended' if v.get('ended') else '',trailer='youtu.be/'+str(v.get('trailer','')))
            d=board.card(raw,kind,n,catalog22.today(),'Onyx')
            if not d:continue
            for z in v['seasons'][:120]:
                s,m,a=(seconds(z[x]) for x in ('s','n','aired'))
                if 0<s<=999 and 0<=a<=m<=1500 and m:
                    d['seasons'].append(dict(s=s,n=m,aired=a,poster=board.art(z.get('poster'))))
            if isinstance(v.get('dates'),list):d['dates']=v['dates'][:2]
            out[k]=d
        except (ValueError,AttributeError,TypeError,KeyError):continue
    return out

def remember(u,state,index):
    wanted=links(state)
    old=load(u.store/LIBRARY,2400000)
    new={}
    fields='title original year imdb tvdb premiered genres duration poster bg rating plot trailer ended seasons announced dates'.split()
    for k in wanted:
        if k in index:new[k]={f:index[k].get(f) for f in fields}
        elif k in old:new[k]=old[k]
    return old==new or (u.allowed() and u.save(u.store/LIBRARY,new))

def normalize(s):
    import unicodedata
    return ' '.join(''.join(c if c.isalnum() else ' ' if c.isspace() else '' for c in unicodedata.normalize('NFKD',str(s)).casefold()).split())

def label(d):
    family='סדרה' if d['kind']=='tvshow' else 'סרט'
    return '   ·   '.join(x for x in (d['title'],family,d.get('year')) if x)

def matches(u,cards,query,tv,page,valid):
    import shelf21
    from urllib.parse import urlencode
    term=normalize(query)
    if not term:return [],False,False
    seen=set()
    hits=[]
    hidden=shelf21.hidden(u)
    def add(d):
        k=board.key(d)
        if k in seen or not d['title'] or (tv and d['kind']!='tvshow'):return
        if board.digest(('film' if d['kind']=='movie' else 'series',d['num'])) in hidden:return
        seen.add(k)
        hits.append(d)
    if page==1:
        for d in cards:
            if any(term in normalize(x) for x in (d['title'],d.get('original',''))):add(d)
    more=online=False
    if valid():
        try:
            route='/3/search/'+('tv' if tv else 'multi')+'?'+urlencode(dict(language='he-IL',include_adult='false',query=query,page=page))
            data=catalog22.provider(u)(route)
            if valid() and isinstance(data,dict) and isinstance(data.get('results'),list):
                online=True
                more=page<min(500,seconds(data.get('total_pages')))
                for row in data['results'][:20]:
                    if not isinstance(row,dict):continue
                    kind={'movie':'movie','tv':'tvshow'}.get(row.get('media_type','tv' if tv else ''))
                    if not kind:continue
                    d=board.card(dict(row,poster=catalog22.picture(row.get('poster_path'),'w342'),original_title=row.get('original_name') or row.get('original_title')),
                         kind,str(row.get('id','')),catalog22.today(),'TMDB')
                    if d:add(d)
        except Exception:pass
    hits.sort(key=lambda d:term not in (normalize(d['title']),normalize(d.get('original',''))))
    return hits,more,online

def fetch(win,caption,fn):
    # Only the caller touches the GUI. Cancelled results never navigate or mutate a list.
    import threading,xbmcgui
    cancelled=threading.Event()
    valid=lambda:not cancelled.is_set() and win.active() and win.u.allowed()
    result=[]
    def work():
        try:result.append(fn(valid))
        except Exception:pass
    thread=threading.Thread(target=work,daemon=True)
    thread.start()
    progress=None
    start=time.monotonic()
    try:
        while thread.is_alive():
            thread.join(.065)
            elapsed=time.monotonic()-start
            if elapsed>.32 and progress is None:
                progress=xbmcgui.DialogProgress()
                progress.create(caption,'אפשר לחזור בכל רגע')
            if not valid() or (progress and progress.iscanceled()):return None
            if elapsed>11:
                win.status='הקטלוג לא הגיב בזמן'
                return None
        if not result:win.status='לא ניתן לטעון כרגע מהקטלוג'
        return result[0] if result and valid() else None
    finally:
        cancelled.set()
        if progress:progress.close()
        if win.active():win.setFocusId(4411)

def find(win):
    import xbmcgui
    query=''
    tv=win.mode==1
    while win.active():
        query=xbmcgui.Dialog().input('שם הסדרה בעברית או באנגלית' if tv else 'שם סרט או סדרה בעברית או באנגלית',defaultt=query).strip()[:100]
        if not normalize(query) or not win.active():return
        page=1
        while win.active():
            ans=fetch(win,'מחפשים בקטלוג',lambda valid:matches(win.u,win.cards,query,tv,page,valid))
            if ans is None:return
            hits,more,online=ans
            head='בחרו כותר' if hits else 'לא נמצאה התאמה'
            if not online:head='הקטלוג לא זמין   ·   תוצאות מהמכשיר' if hits else 'אין חיבור לקטלוג ואין התאמה במכשיר'
            ops=[label(d) for d in hits]
            if more:ops.append('לתוצאות הבאות')
            if page>1:ops.append('לתוצאות הקודמות')
            ops.append('חיפוש אחר' if hits else 'נסו שם אחר או איות באנגלית')
            options=[]
            for idx,line in enumerate(ops):
                title=hits[idx] if idx<len(hits) else {}
                sub=title.get('original','')
                item=xbmcgui.ListItem(label=line,label2=sub if sub and sub!=title.get('title') else title.get('title',''))
                if title.get('poster'):item.setArt({'thumb':title['poster']})
                options.append(item)
            i=win.dialog(head,options)
            if i<0:return
            if i<len(hits):return hits[i]
            if i==len(ops)-1:break
            page+=1 if more and i==len(hits) else -1

def resolve(win,row):
    k=board.key(row)
    cur=win.index.get(k)
    if cur and not ((win.mode==1 and not cur['s']) or (win.mode==5 and not cur['trailer']) or (win.mode==4 and not cur['genres'])):return cur
    data=fetch(win,'טוענים פרטי כותר',lambda valid:expand(win.u,[row],valid,row['kind'],force=True,clips=win.mode==5))
    if data is None:return
    if k in data:
        win.cards,win.cache=board.snapshot(win.u)
        win.initial=board.key(win.item()) if win.item() else ''
        win.start()
        return win.index.get(k)
    win.status='פרטי הכותר לא זמינים כרגע'
