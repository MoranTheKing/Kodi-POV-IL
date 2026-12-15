"""Read-only series context and explicit continuation via the normal POV route."""
from studio_core21 import rows,obj,seconds
from urllib.parse import urlsplit,parse_qs
import re,datetime,json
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
def series(db,ident):
 rec=rows(db/'metacache.db',"SELECT meta FROM metadata WHERE db_type='tvshow' AND tmdb_id=? AND length(meta)<850000 LIMIT 1",(ident,))
 m=obj(rec[0][0])if rec else {}
 if str(m.get('tmdb_id'))!=ident or m.get('adult') or not isinstance(m.get('season_data'),list):return {}
 return {seconds(s.get('season_number')):s for s in m['season_data'][:180]if isinstance(s,dict)and 0<seconds(s.get('season_number'))<=999 and 0<seconds(s.get('episode_count'))<=5000 and aired(s.get('air_date'))}
def continuation(db,ident,seasons):
 if not seasons:return
 completed=set();progress=[];last=[]
 for name in ('watched.db','traktcache.db'):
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
 seasons=series(u.pov,ident);target=continuation(u.pov,ident,seasons)
 if sid(u)!=ident:return
 if not play:
  window.clearProperty('onyx.series')
  for n in range(1,41):
   plot=seasons.get(n,{}).get('overview','')
   v=u.clean(plot)if isinstance(plot,str)else ''
   if len(v)>145:v=v[:144].rsplit(' ',1)[0].rstrip('. ,')+'…'
   window.setProperty('onyx.plot'+str(n),v)
  window.setProperty('onyx.resume',caption(target))
  if sid(u)==ident:window.setProperty('onyx.series',ident)
  return
 if not target or window.getProperty('onyx.series')!=ident or window.getProperty('onyx.resume')!=caption(target):return
 if not u.xbmcgui.Dialog().yesno('המשך צפייה','לנגן את פרק %d בעונה %d?'%(target[1],target[0])):return
 if sid(u)!=ident or target!=continuation(u.pov,ident,series(u.pov,ident)) or sid(u)!=ident:return
 u.call('RunPlugin("plugin://plugin.video.pov/?mode=play_media&mediatype=episode&tmdb_id=%s&season=%d&episode=%d")'%(ident,target[0],target[1]))
