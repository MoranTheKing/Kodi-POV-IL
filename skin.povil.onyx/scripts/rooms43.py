"""Bounded on-demand projection of the current profile. No resident Home thread."""
import ast
import datetime
import json
import math
import re
import time
from studio_core21 import rows,load,seconds,genres,history,tmdb_art,availability,digest
import evidence43 as he

STORE='screen43.json'
FILTERS=('רק עם עברית','ממוצע 7 ומעלה','טרם ראיתי','יצאו בשנה האחרונה','עד 90 דקות','עונות שהושלמו','סדרות שהסתיימו','כל העונה בעברית','עד 12 שעות לסיום','בלי אימה')
RULES=('כתוביות בעברית','סנכרון מאומת','עונה שלמה בעברית','העונה הסתיימה','עונה נוספת','מקור 4K','שדרוג איכות','תרגום אנושי')
MODES=('הבית שלי','מוכן לבינג׳','חדר ההמתנה','שמורים','שילוב','זפזופ','ניגון חכם')
def key(d):
    return d['kind']+':'+str(d['num'])

def year(v):
    m=re.fullmatch(r'(19\d\d|20\d\d).*',str(v or ''))
    return m[1] if m else ''

def art(v):
    return tmdb_art(str(v or '').split('?',1)[0])

def clean(x):
    return re.sub(r'\[.*?\]|[\\\r\n\t]',' ',str(x or '')[:350]).strip()[:150]

def season_data(raw,today):
    # Never count season zero, undated/future premieres, or infer completion from episode_count.
    data=raw.get('season_data') or raw.get('seasons')
    if not isinstance(data,list):return []
    total=seconds(raw.get('total_aired_eps'))
    last=raw.get('last_episode_to_air')
    last=last if isinstance(last,dict) and str(last.get('air_date') or 'z')<=today else {}
    seasons=[]
    count=0
    for row in sorted([v for v in data[:120] if isinstance(v,dict)],key=lambda x:seconds(x.get('season_number'))):
        s,n=seconds(row.get('season_number')),seconds(row.get('episode_count'))
        date=str(row.get('air_date') or '')
        if not (0<s<=999 and 0<n<=1500 and re.fullmatch(r'\d{4}-\d\d-\d\d',date)):continue
        if date>today:continue
        if len(seasons) and s<=seasons[-1]['s']:continue
        if s==seconds(last.get('season_number')):
            aired=min(n,seconds(last.get('episode_number')))
        else:
            aired=min(n,max(0,total-count)) if total else 0
        # Total-air counts may belong to previous season numbering.
        if s!=len(seasons)+1 and s!=seconds(last.get('season_number')):aired=0
        count+=n
        seasons.append(dict(s=s,n=n,aired=aired,poster=art('https://image.tmdb.org/t/p/w342'+str(row.get('poster_path','')))))
    return seasons

def card(raw,kind,n,today,source):
    if not isinstance(raw,dict) or raw.get('adult') or kind not in ('movie','tvshow'):return
    if not re.fullmatch('[1-9][0-9]{0,8}',n) or str(raw.get('tmdb_id') or raw.get('tmdb') or n)!=n:return
    if raw.get('mediatype') not in (None,kind):return
    title=clean(raw.get('tvshowtitle') or raw.get('title') or raw.get('name'))
    if not title:return
    im=str(raw.get('imdb_id') or raw.get('imdb') or '')
    premiered=str(raw.get('premiered') or raw.get('first_air_date') or raw.get('release_date') or '')
    if re.fullmatch(r'\d{4}-\d\d-\d\d',premiered) and premiered>today:return
    tv=kind=='tvshow'
    status=str(raw.get('status') or '').lower()
    trailer=re.search(r'(?:video_id=|watch\?v=|youtu.be/)([A-Za-z0-9_-]{11})(?:[&?#]|$)',str(raw.get('trailer') or ''))
    try:rating=float(raw.get('rating') or raw.get('vote_average') or 0)
    except (TypeError,ValueError):rating=0
    dur=seconds(raw.get('duration'))
    if not dur and raw.get('runtime'):dur=seconds(raw.get('runtime'))*60
    dates=[]
    details=raw.get('extra_info') if isinstance(raw.get('extra_info'),dict) else raw
    if tv:
        for field in ('last_episode_to_air','next_episode_to_air'):
            e=details.get(field)
            if isinstance(e,dict) and re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',str(e.get('air_date',''))):
                dates.append([seconds(e.get('season_number')),seconds(e.get('episode_number')),e['air_date']])
    return dict(kind=kind,num=n,title=title,dates=dates,imdb=im if he.valid_id(im) else '',
       original=clean(raw.get('original_title') or raw.get('original_name') or raw.get('originaltitle') or title),
       tvdb=str(seconds(raw.get('tvdb_id') or raw.get('tvdb'))),year=year(raw.get('year') or premiered),
       premiered=premiered,genres=genres(raw.get('genre') or raw.get('genres')),duration=dur,
       poster=art(raw.get('poster')),bg=art(raw.get('fanart') or raw.get('bg')),logo=art(raw.get('clearlogo')),
       rating=round(rating,1) if 0<rating<=10 else 0,source=source,plot=clean(raw.get('plot') or raw.get('overview')),
       trailer=trailer[1] if trailer else '',ended=status in ('ended','canceled','cancelled','הסתיימה','בוטלה'),
       seasons=season_data(raw,today) if tv else [],announced=seconds(raw.get('total_seasons') or raw.get('number_of_seasons')))

def snapshot(u):
    if not u.allowed():return [],{}
    import shelf21
    from badges23 import ratings
    today=datetime.date.today().isoformat()
    state=load(u.store/STORE,96_000)
    grid={}
    um=u.root/'addon_data/plugin.video.umbrella'
    on=u.vis('System.AddonIsEnabled(plugin.video.umbrella)')
    top=load(u.root/'addon_data/plugin.program.kodipovilwizard/community_top.json',32000)
    chart={}
    for kind,name in [('tvshow','tv'),('movie','movie')]:
        ids=top.get(name)
        if isinstance(ids,list):
            for i,n in enumerate(ids[:10]):
                if type(n) is int and n>0:chart[kind+':'+str(n)]=i+1
    wanted=list(chart)
    for field in ('wait','mix','saved'):
        group=state.get(field)
        if isinstance(group,(list,dict)):wanted.extend(list(group)[:50])
    wanted={k.split(':')[-1] for k in wanted if isinstance(k,str) and re.fullmatch(r'(movie|tvshow):\d{1,9}',k)}
    if on:
        sql="SELECT tmdb,item FROM meta WHERE length(item)<64000 ORDER BY rowid DESC LIMIT 90"
        for n,t in rows(um/'metadata.db',sql):
            try:
                if not isinstance(t,str) or t.count('[')+t.count('{')>450:continue
                v=ast.literal_eval(t)
                if not isinstance(v,dict):continue
                z=card(v,v.get('mediatype'),str(n),today,'Umbrella')
                if z:grid.setdefault(key(z),z)
            except (ValueError,TypeError,AttributeError,SyntaxError,RecursionError,OverflowError):continue
    sql='SELECT db_type,tmdb_id,meta FROM metadata WHERE length(meta)<100000 '
    data=[]
    if wanted:
        data+=rows(u.pov/'metacache.db',sql+'AND tmdb_id IN ('+','.join('?'*len(wanted))+') LIMIT 120',tuple(wanted))
    for kind in ('movie','tvshow'):
        data+=rows(u.pov/'metacache.db',sql+'AND db_type=? ORDER BY rowid DESC LIMIT 120',(kind,))
    for typ,n,t in data:
        try:
            z=card(json.loads(t),typ,str(n),today,'POV')
            if z:grid[key(z)]=z
        except (ValueError,AttributeError,TypeError,RecursionError,OverflowError):continue
    if not u.allowed():return [],{}
    import expand43
    for k,v in expand43.stored(u).items():
        if k in grid:
            old=grid[k]
            if not v.get('imdb'):v['imdb']=old['imdb']
            if not v.get('trailer'):v['trailer']=old['trailer']
            if not v.get('duration'):v['duration']=old['duration']
            v['logo']=old.get('logo','')
        grid[k]=v
    for k,d in expand43.restored(u,expand43.links(state)-grid.keys()).items():grid[k]=d
    hidden=shelf21.hidden(u)
    seen,weights,resume,fav=history(u.pov)
    if on:
        for typ,n in rows(um/'watched.db','SELECT media_type,tmdb_id FROM watched WHERE CAST(overlay AS INTEGER) IN (5,7) ORDER BY rowid DESC LIMIT 600'):
            if typ in ('movie','tvshow'):seen.add((typ,str(n)))
    cache=he.info(u)
    for typ in ('movie','tvshow'):
        he.aliases(cache,{d['num']:d['imdb'] for d in grid.values() if d['kind']==typ},typ)
    result=[]
    for k,d in grid.items():
        if digest(('film' if d['kind']=='movie' else 'series',d['num'])) in hidden:continue
        d['rank']=chart.get(k,0)
        ident=(d['kind'],d['num'])
        d['seen']=ident in seen or ident in resume
        d['favorite']=ident in fav
        d['avg']=0
        result.append(d)
    result.sort(key=lambda x:(x['rank'] or 100,not x['favorite'],x['seen']))
    folder=u.root/'addon_data/plugin.program.kodipovilwizard/ratings'
    now=time.time()
    for d in result[:90]:
        prefix='movie-' if d['kind']=='movie' else 'show-'
        info=load(folder/(prefix+d['imdb']+'.json'),4096) if d['imdb'] else {}
        rt=ratings(dict(own=d['rating']),info,now)
        if rt.get('avg') and any(rt.get(v) for v in ('imdb','trakt','meta','tomato','letterboxd')):
            d['avg']=float(rt['avg'])
    refresh(result,cache)
    return result,cache

def update(d,cache,season=None):
    n=d['num']
    tv=d['kind']=='tvshow'
    cur=next((v for v in d['seasons'] if v['s']==season),None) if season else None
    cur=cur or (d['seasons'][-1] if d['seasons'] else None)
    d.update(s=cur['s'] if cur else 0,count=cur['n'] if cur else 0,aired=cur['aired'] if cur else 0)
    total=d['count']
    s=d['s']
    d['matched']=sum(1 for a,b in cache.get('_episodes',{}).get(n,set()) if a==s and 0<b<=total)
    d['complete']=bool(total and d['aired']==total)
    d['binge']=d['complete'] and d['matched']==total
    d['he']=availability(cache,n,1,1) if tv else availability(cache,n)
    d['partial']=bool(tv and not d['he'] and cache.get('_episodes',{}).get(n))
    d['note']=('עברית בפרק הראשון' if tv and d['he'] else d['he'])
    if d['partial']:
        ss,ee=min(cache['_episodes'][n])
        d['note']='נמצאה עברית בעונה %d, פרק %d'%(ss,ee)
    row=cache.get(he.media(n,1,1) if tv else he.media(n))
    row=row if d['he'] and isinstance(row,dict) else {}
    d['sync']=isinstance(row.get('sync_rel'),list) and any(isinstance(x,str) and x.strip() for x in row['sync_rel'])
    d['human']=row.get('human') is True
    return d

def refresh(cards,cache):
    index={}
    for k in cache:
        if ':episode:' not in k:continue
        n,s,e=he.parts(k)
        if s and e and availability(cache,n,s,e):index.setdefault(n,set()).add((s,e))
    cache['_episodes']=index
    for d in cards:update(d,cache,d.get('s'))

def priorities(items):
    result={}
    for d in items[:100]:
        if not isinstance(d,dict) or d.get('kind') not in ('movie','tvshow') or d.get('adult'):continue
        n=str(d.get('num',''))
        if not re.fullmatch('[1-9][0-9]{0,8}',n):continue
        result.setdefault(key(d),dict(kind=d['kind'],num=n))
    return result

def weekend(d):
    # Give priority to a verified whole season, then a short movie with known Hebrew.
    if d.get('seen'):return 4
    if d.get('binge'):return 0
    if d.get('he') and d['kind']=='movie' and 0<d.get('duration',0)<=7200:return 1
    if d.get('he'):return 2
    return 3

def matches(d,filters,today):
    conditions=[d['he'] or d.get('partial',False),d['avg']>=7,not d['seen'],False,0<d['duration']<=5400,d['complete'],d['ended'],d['binge'],
                d['complete'] and 0<d['duration']*d['count']<=43200,
                not set(d['genres']) & {'אימה','Horror'}]
    if 3 in filters:
        try:conditions[3]=0<=(today-datetime.date.fromisoformat(d['premiered'])).days<365
        except ValueError:pass
    return all(conditions[k] for k in filters if type(k) is int and 0<=k<len(conditions))

def blend(items,a,b,amount=2):
    left=set(a['genres'])
    right=set(b['genres'])
    if not left or not right or key(a)==key(b):return []
    out=[]
    for d in items:
        if key(d) in (key(a),key(b)):continue
        g=set(d['genres'])
        if not g&left or not g&right:continue
        shared=len(g&left&right)
        v=(len(g&left)/len(left))*amount+(len(g&right)/len(right))*(4-amount)
        both=bool(g&(left-right) and g&(right-left))
        out.append((both,v+shared*.12,d['avg'] or d['rating'],d))
    return [v[-1]for v in sorted(out,key=lambda r:r[:-1],reverse=True)]

def rule(d,i):
    return dict(rule=i,s=d.get('s',0),announced=d['announced'],quality=d.get('quality',0),
                at=int(time.time()))

def ready(d,r):
    i=r.get('rule')
    match=d.get('he','')
    return {0:bool(match),1:bool(d.get('sync')),2:d['binge'],3:d['complete'],
            4:d['announced']>max(r.get('announced',0),r.get('s',0)),5:d.get('quality',0)>=2160,
            6:d.get('quality',0)>r.get('quality',0)>0,7:bool(d.get('human'))}.get(i,False)
