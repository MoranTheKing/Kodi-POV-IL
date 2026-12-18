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

def expand(u,visible,valid,kind='tvshow',page=1):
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
        if key in data and time.time()-data[key]['at']<43200:continue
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
            info['runtime']=next(iter(raw.get('episode_run_time')or []),None) or last.get('runtime')
        for clip in (raw.get('videos') or {}).get('results',[]):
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
