"""Read-only series context and explicit continuation via the normal POV route."""
from studio_core21 import rows,obj,seconds
from urllib.parse import urlsplit,parse_qs
import re,datetime,json
import out5
def sid(u):
 if not u.allowed()or not u.vis('Window.IsActive(videos) + Container.Content(seasons) + Control.IsVisible(502) + !Player.HasVideo'):return ''
 url=urlsplit(u.get('Container.FolderPath'));q=parse_qs(url.query)
 if url.scheme!='plugin'or url.netloc!='plugin.video.pov'or q.get('mode')!=['build_season_list']:return ''
 ids=q.get('tmdb_id',[])
 if len(ids)!=1 or not re.fullmatch('[1-9][0-9]{0,9}',ids[0]):return ''
 curr=u.get('Container(502).ListItem.UniqueID(tmdb)')
 return ids[0] if curr==ids[0]else ''
def aired(raw):
 try:return isinstance(raw,str)and len(raw)==10 and datetime.date.fromisoformat(raw)<=datetime.date.today()
 except ValueError:return False
def show_info(db,ident):
 rec=rows(db/'metacache.db',"SELECT meta FROM metadata WHERE db_type='tvshow' AND tmdb_id=? AND length(meta)<850000 LIMIT 1",(ident,))
 m=obj(rec[0][0])if rec else {}
 if str(m.get('tmdb_id'))!=ident or m.get('adult') or not isinstance(m.get('season_data'),list):return {}
 return m
def series(db,ident,info=None):
 m=show_info(db,ident) if info is None else info
 if not m:return {}
 return {seconds(s.get('season_number')):s for s in m['season_data'][:180]if isinstance(s,dict)and 0<seconds(s.get('season_number'))<=999 and 0<seconds(s.get('episode_count'))<=5000 and aired(s.get('air_date'))}
def continuation(db,ident,seasons,services=("trakt",)):
 if not seasons:return
 completed=set();progress=[];last=[]
 for name in ['watched.db']+[k+'cache.db' for k in ('trakt','mdbl') if k in services]:
  src=db/name
  for s,e,at in rows(src,"SELECT season,episode,last_played FROM watched_status WHERE media_id=? AND db_type IN ('episode','tvshow') ORDER BY last_played DESC LIMIT 1200",(ident,)):
   pair=seconds(s),seconds(e)
   if pair[0]in seasons and pair[1]>0:
    completed.add(pair);last.append((str(at or ''),pair))
  for s,e,at,offset in rows(src,"SELECT season,episode,last_played,curr_time FROM progress WHERE media_id=? AND db_type IN ('episode','tvshow') ORDER BY last_played DESC LIMIT 30",(ident,)):
   s=seconds(s);e=seconds(e)
   if s in seasons and 0<e<=seconds(seasons[s]['episode_count']) and seconds(offset)>0:progress.append((str(at or ''),s,e))
 latest=max(last)if last else None
 for at,s,e in sorted(progress,reverse=True):
  if (s,e)not in completed and (not latest or at>=latest[0]):return (s,e,'המשך צפייה')
 if not latest:return
 s,e=latest[1]
 if e==seconds(seasons[s]['episode_count']):s+=1;e=0
 if s not in seasons or e+1>seconds(seasons[s]['episode_count'])or(s,e+1)in completed:return
 # Never infer the air date of a later episode from the season premiere.
 if e:
  rec=rows(db/'metacache.db','SELECT meta FROM season_metadata WHERE tmdb_id=? AND length(meta)<1500000 LIMIT 1',(ident+'_'+str(s),))
  if not rec:return
  try:items=json.loads(rec[0][0])
  except (ValueError,TypeError,RecursionError):return
  if not isinstance(items,list)or not any(isinstance(d,dict)and seconds(d.get('episode'))==e+1 and seconds(d.get('season'))==s and aired(d.get('premiered'))for d in items):return
 return (s,e+1,'הפרק הבא')
def caption(target):
 if not target:return ''
 s,e,label=target
 return '%s   ·   עונה %d   ·   פרק %d'%(label,s,e)
def perform(u,play=False):
 ident=sid(u)
 if not ident:return
 window=u.xbmcgui.Window(10025)
 import plan40
 connected=plan40.connected()
 info=show_info(u.pov,ident)
 seasons=series(u.pov,ident,info);target=continuation(u.pov,ident,seasons,connected)
 if sid(u)!=ident:return
 if not play:
  detail=timeline(u.pov,ident,services=connected,info=info)
  if sid(u)!=ident:return
  put_timeline(window,detail)
  for k,v in zip(('startof','start'),begins(info)):window.setProperty('onyx41.'+k,v)
  window.clearProperty('onyx.series')
  for n in range(1,41):
   plot=seasons.get(n,{}).get('overview','')
   v=u.clean(plot)if isinstance(plot,str)else ''
   if len(v)>235:v=v[:234].rsplit(' ',1)[0].rstrip('. ,')+'…'
   window.setProperty('onyx.plot'+str(n),v)
  window.setProperty('onyx.resume',caption(target))
  if sid(u)==ident:window.setProperty('onyx.series',ident)
  return
 if not target or window.getProperty('onyx.series')!=ident or window.getProperty('onyx.resume')!=caption(target):return
 if not u.xbmcgui.Dialog().yesno('המשך צפייה','לנגן את פרק %d בעונה %d?'%(target[1],target[0])):return
 if sid(u)!=ident or target!=continuation(u.pov,ident,series(u.pov,ident),plan40.connected()) or sid(u)!=ident:return
 u.call('RunPlugin("plugin://plugin.video.pov/?mode=play_media&mediatype=episode&tmdb_id=%s&season=%d&episode=%d")'%(ident,target[0],target[1]))

def begins(info,today=None):
 """The season that is still to come: its number, and when it begins."""
 today=today or datetime.date.today();found=[]
 for rec in info.get('season_data') or []:
  s=seconds(rec.get('season_number')) if isinstance(rec,dict) else 0
  day=out5.held(info,rec.get('air_date')) if s else None
  if day and day>=today:found.append((day,s))
 return (str(min(found)[1]),'מתחילה '+out5.on(min(found)[0],today)) if found else ('','')

def timeline(db,ident,today=None,services=(),info=None):
 """Bounded profile-local season summary. Ignore specials, future releases and duplicates."""
 today=today or datetime.date.today()
 if info is None:info=show_info(db,ident)
 if not info or str(info.get('tmdb_id'))!=ident:return {}
 def date(value):
  try:return datetime.date.fromisoformat(value) if isinstance(value,str) and len(value)==10 else None
  except ValueError:return None
 def valid_duration(value):
  v=seconds(value)
  return v if 60<=v<=21600 else 0
 season_list={}
 for rec in info['season_data'][:180]:
  if not isinstance(rec,dict):continue
  s,total=seconds(rec.get('season_number')),seconds(rec.get('episode_count'))
  if 0<s<=999 and 0<total<=5000 and date(rec.get('air_date')):season_list[s]=(total,date(rec['air_date']))
 if not season_list:return {}
 extra=info.get('extra_info')
 extra=extra if isinstance(extra,dict) else {}
 upcoming=[]
 for s,(total,premiere) in season_list.items():
  if premiere>today:upcoming.append((premiere,s,1))
 nxt=extra.get('next_episode_to_air')
 if isinstance(nxt,dict) and str(nxt.get('show_id') or ident)==ident:
  s,e,day=seconds(nxt.get('season_number')),seconds(nxt.get('episode_number')),date(nxt.get('air_date'))
  if s and e and day and day>=today:upcoming.append((day,s,e))
 counts={s:v[0] for s,v in season_list.items() if v[1]<=today}
 if not counts:return {}
 # A scheduled second half of a season is not yet watchable.
 for day,s,e in upcoming:
  if s in counts and day>today:counts[s]=min(counts[s],e-1)
 watched=set();partial={}
 for dbname in ['watched.db']+[k+'cache.db' for k in ('trakt','mdbl')if k in services]:
  for s,e in rows(db/dbname,"SELECT season,episode FROM watched_status WHERE media_id=? AND db_type IN ('episode','tvshow') LIMIT 8000",(ident,)):
   s,e=seconds(s),seconds(e)
   if s in counts and 0<e<=counts[s]:watched.add((s,e))
  for s,e,offset in rows(db/dbname,"SELECT season,episode,curr_time FROM progress WHERE media_id=? AND db_type IN ('episode','tvshow') LIMIT 256",(ident,)):
   pair=seconds(s),seconds(e)
   if pair[0] in counts and 0<pair[1]<=counts[pair[0]]:partial[pair]=max(partial.get(pair,0),seconds(offset))
 # Read at most the latest eight seasons. Missing lengths may be estimated
 # from this show only, never from a fixed generic runtime.
 runtimes={};pending=set();samples=[]
 keys=[ident+'_'+str(s) for s in sorted(counts)[-8:]]
 sql='SELECT tmdb_id, meta FROM season_metadata WHERE tmdb_id IN ('+','.join('?'for _ in keys)+') AND length(meta)<=540000'
 for key,blob in rows(db/'metacache.db',sql,keys):
  try:episodes=json.loads(blob)
  except (ValueError,TypeError,RecursionError):continue
  if not isinstance(episodes,list):continue
  for entry in episodes[:500]:
   if not isinstance(entry,dict):continue
   s,e=seconds(entry.get('season')),seconds(entry.get('episode'))
   if s not in counts or not 0<e<=season_list[s][0] or key!=ident+'_'+str(s):continue
   stamp=date(entry.get('premiered'))
   if stamp and stamp>today:
    pending.add((s,e));upcoming.append((stamp,s,e));continue
   duration=valid_duration(entry.get('duration'))
   if duration:runtimes[s,e]=duration;samples.append(duration)
 watched-=pending
 avg=valid_duration(info.get('duration')) or (round(sum(samples)/len(samples)) if samples else 0)
 from collections import Counter
 future=Counter(s for s,e in pending if e<=counts[s])
 completed=Counter(s for s,e in watched)
 total=sum(counts.values())-sum(future.values())
 seen=len(watched)
 left=max(0,total-seen)
 remain=left*avg
 for pair,sec in runtimes.items():
  if pair not in watched and pair not in pending and pair[1]<=counts[pair[0]]:remain+=sec-avg
 for pair,offset in partial.items():
  if pair not in watched and pair not in pending:remain-=min(offset,runtimes.get(pair,avg))
 mins=max(1,round(remain/60))
 length=('%d ש׳ ו־%d דק׳'%divmod(mins,60) if mins%60 else '%d ש׳'%(mins//60)) if mins>=60 else '%d דק׳'%mins
 summary=('%d%%   ·   %d מתוך %d פרקים'%(min(99,round(100*seen/total)) if left else 100,seen,total)) if total else ''
 eta=('נותרו כ־'+length if avg else 'משך הפרקים לא ידוע') if left else ('כל הפרקים ששודרו נצפו' if total else '')
 next_label=''
 upcoming=[v for v in upcoming if v[1:] not in watched]
 if upcoming:
  day,s,e=min(upcoming);day=out5.held(info,str(day)) or day
  next_label=('עונה %d   ·   פרק %d   ·   '%(s,e))+('היום' if day<=today else 'מחר' if (day-today).days==1 else day.strftime('%d.%m.%y'))
 marks=[]
 for s,count in sorted(counts.items()):
  available=count-future[s]
  done=completed[s]
  marks.append((s,done,available))
 return dict(summary=summary,eta=eta,next=next_label,marks=marks,left=left,watched=seen,minutes=mins if avg and left else 0)


def put_timeline(window,detail):
 # Keep the first and most recent seasons visible even for a long-running show.
 for key in ('summary','eta','next'):window.setProperty('onyx41.'+key,detail.get(key,''))
 marks=detail.get('marks',[])
 if len(marks)>8:marks=marks[:1]+[(0,0,0)]+marks[-6:]
 for n in range(8):
  s,done,total=marks[n] if n<len(marks) else (None,0,0)
  prefix='onyx41.'+str(n)
  window.setProperty(prefix+'num',str(s) if s else ('…' if s==0 else ''))
  window.setProperty(prefix+'state','done' if total and done>=total else 'started' if done else '')
