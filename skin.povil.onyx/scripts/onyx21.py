"""Onyx Studio. A local, profile-scoped helper for the sibling skin only."""
import sys,os,time
import ask62
import wait62
# During cold Home startup only, run the standard profile bootstrap and
# the observer in one interpreter. Other requests keep their normal scope.
if __name__=='__main__' and sys.argv[1:2]==['boot42']:
 import xbmc,xbmcvfs
 import povil_place
 wiz=povil_place.path('special://home/addons/plugin.program.kodipovilwizard/')
 if os.path.isfile(os.path.join(wiz,'profile_bootstrap.py')):
  sys.path.insert(0,wiz)
  try:
   import profile_bootstrap
   profile_bootstrap.resume()
  except Exception as error:
   xbmc.log('[Profiles] bootstrap deferred: '+type(error).__name__,xbmc.LOGWARNING)
  finally:
   sys.path.remove(wiz)
 # Publish only a readiness flag. POV still owns ordering, cache checks,
 # item actions and playback. The Wizard refreshes the chart as usual.
 try:
  import json,xbmcgui
  home42=xbmcgui.Window(10000)
  if (not home42.getProperty('povil.community.session')
      and xbmc.getCondVisibility('System.AddonIsEnabled(plugin.program.kodipovilwizard) + !Skin.HasSetting(POVILChild)')
      and home42.getProperty('POVIL.ChildProfile')!='true'):
   active42=xbmcvfs.translatePath('special://profile/')
   chart42=os.path.join(active42,'addon_data','plugin.program.kodipovilwizard','community_top.json')
   if not os.path.exists(os.path.join(active42,'povil.child-profile')) and os.path.isfile(chart42):
    with open(chart42,'rb') as fp42:
     saved42=json.loads(fp42.read(32000))
    for kind42 in ('movie','tv'):
     ids42=saved42.get(kind42)
     if (isinstance(ids42,list) and len({i for i in ids42 if type(i) is int and 0<i<100000000})>=5
         and not home42.getProperty('povil.community.session')
         and active42==xbmcvfs.translatePath('special://profile/')):
      home42.setProperty('povil.community.'+kind42,'1')
 except (OSError,ValueError,TypeError,AttributeError,RuntimeError,RecursionError):
  pass
 sys.argv[1]='watch'
import re,json,math
from pathlib import Path
from urllib.parse import urlsplit,parse_qs,quote,unquote
import xbmc,xbmcgui,xbmcvfs
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from studio_core21 import *
from five_about import about
tr=xbmcvfs.translatePath
skin='skin.povil.onyx'
root=Path(tr('special://profile/'))
def scope():return (str(root),xbmc.getInfoLabel('System.ProfileName'))
who=scope()
store=root/'addon_data'/skin
pov=root/'addon_data/plugin.video.pov'
subs=root/'addon_data/service.subtitles.kodipovilai'
home=xbmcgui.Window(10000)
get=xbmc.getInfoLabel;vis=xbmc.getCondVisibility
p=home.getProperty;setp=home.setProperty
call=xbmc.executebuiltin
gold='FFFFD799'
mon=xbmc.Monitor()
def same():
 return xbmc.getSkinDir()==skin and Path(tr('special://profile/'))==root and who==scope()
def child():
 return vis('Skin.HasSetting(POVILChild)') or p('POVIL.ChildProfile').lower()=='true'
def allowed():
 if not same() or child() or (root/'povil.child-profile').exists():return False
 try:
  import povil_place
  path=povil_place.path('special://home/addons/plugin.program.kodipovilwizard/resources/libs/patches')
  if path not in sys.path:sys.path.append(path)
  import profile_age_guard
  return profile_age_guard.active_policy() is None
 except Exception:return False
def note(t):xbmcgui.Dialog().notification('Onyx',t,time=2700,sound=False)
def clean(s):
 # Strip provider markup before removing the reserved brackets.
 s=re.sub(r'\[/?(?:COLOR(?:\s*[^]]*)?|B|I|LIGHT|UPPERCASE|LOWERCASE|CAPITALIZE|CR)\]', ' ',str(s),flags=re.I)
 return ' '.join(re.sub(r'[\[\]$]',' ',s).split())[:200]
imageurl=tmdb_art
def save(f,data):
 if not allowed():return
 try:
  store.mkdir(parents=True,exist_ok=True)
  temp=f.with_suffix('.tmp')
  temp.write_text(json.dumps(data,separators=(',',':')),encoding='utf8')
  temp.replace(f)
  return True
 except OSError:return False
def query(label):
 path=get(label+'FolderPath')
 if not path.startswith('plugin://plugin.video.pov/?'):return {}
 q=parse_qs(urlsplit(path).query)
 return {k:v[0]for k,v in q.items() if len(v)==1}
def title(label,seen=None,kind=None):
 q=query(label)
 mode=q.get('mode')
 # POV opens a series of one season straight on its episodes, and with its own smart play on the next one.
 whole=mode in ('build_season_list','smart_play_media') or mode=='build_episode_list' and q.get('season')=='all'
 if mode!='play_media' and not whole:return
 typ='tvshow' if whole else q.get('mediatype','movie')
 if typ not in ('tvshow','movie','episode'):return
 num=q.get('tmdb_id','')
 if not re.fullmatch('[0-9]{1,10}',num):return
 f=lambda k:get(label+k)
 season=seconds(q.get('season','0'));episode=seconds(q.get('episode','0'))
 if typ=='episode' and not episode:return
 if seen is not None and ((kind!='continue' and kind!=typ) or (typ,num,season,episode) in seen):return
 name=clean(f('Title')or f('Label'))
 poster=f('Art(poster)')
 if not name or not poster:return
 return dict(num=num,kind=typ,title=name,genres=genres(f('Genre')),duration=seconds(f('Duration(mins)'))*60,
             played=seconds(f('PlayCount')),pct=seconds(f('PercentPlayed')),poster=poster,bg=f('Art(fanart)'),
             year=f('Year'),premiered=f('Premiered'),rating=f('Rating'),season=season,episode=episode)
def count(n):return min(30,seconds(get('Container(%d).NumItems'%n)))
def prefix(n,j):return 'Container(%d).ListItemAbsolute(%d).'%(n,j)
def active():
 v=p('povil.focus')
 if v.isdigit()and 5000<int(v)<5200:return 'Container('+v+').ListItem.'
 return 'Container(%d).ListItem.'%({'movies':5011,'tv':5021,'continue':5102,'kids':5051}.get(p('povil.tab'),5011))
def bare62(full,series=''):
 name=re.sub(r'^\s*\[?\d{1,4}[-./]\d{1,2}[-./]\d{1,4}\]?\s*[-:·]*\s*','',full)
 if series and name.startswith(series):name=name[len(series):].lstrip(' ·-–:')
 return re.sub(r'^\s*\d{1,3}x\d{1,4}\s*[-:·]*\s*','',name,flags=re.I)or name or full
def catalog(kind):
 result=[];seen=set()
 ids={'movie':(5011,5012,5013,5014,5015,5016,5017,5018),'tvshow':(5021,5022,5023,5024,5025,5026),'continue':(5102,5103,5101)}[kind]
 import evidence43
 he=evidence43.info(context23())
 for n in ids:
  if not same() or child():return []
  for j in reversed(range(count(n))):
   if len(result)>=60:break
   d=title(prefix(n,j),seen,kind)
   if not d or (kind!='continue' and d['kind']!=kind):continue
   if d['kind']=='episode':d['series']=clean(get(prefix(n,j)+'TVShowTitle'));d['title']=bare62(d['title'],d['series'])
   if d['kind']=='episode' and vis('Skin.HasSetting(StudioPrivacy)') and not d['played']:
    d['title']='עונה %d  ·  פרק %d'%(d['season'],d['episode']);d['bg']='';d['poster']=get(prefix(n,j)+'Art(tvshow.poster)') or 'povil/ambient.jpg'
   key=d['kind'],d['num'],d['season'],d['episode']
   seen.add(key)
   d['he']=''
   d['nextup']=n==5101 and d['kind']=='episode'
   d['elapsed']=d['duration']*min(100,d['pct'])//100
   result.append(d)
  if len(result)>=44:break
 he=evidence43.mapped(context23(),result,he)
 for d in result:d['he']=evidence43.inspect(he,d)
 return apply_catalog(result,pov/'metacache.db')
def open_item(d):
 if not allowed():return
 if not re.fullmatch('[0-9]{1,10}',d['num']):return
 if d['kind'] in ('movie','tvshow') and vis('System.AddonIsEnabled(plugin.video.umbrella)'):
  import engine43
  u=context23()
  if engine43.preferred(u)=='Umbrella':return engine43.launch(u,d,'Umbrella')
 base='plugin://plugin.video.pov/?mode='
 if d['kind']=='tvshow':
  call('ActivateWindow(Videos,"'+base+'build_season_list&tmdb_id='+d['num']+'",return)')
 elif d['kind']=='movie':
  call('RunPlugin("'+base+'play_media&mediatype=movie&tmdb_id='+d['num']+'")')
 else:
  # Keep the original episode route and provider context.
  for n in (5102,5103,5101):
   for j in range(count(n)):
    t=title(prefix(n,j))
    if t and all(t[k]==d[k]for k in ('kind','num','season','episode')):
     call('SetFocus(%d,%d,absolute)'%(n,j));xbmc.sleep(280)
     a=title('Container(%d).ListItem.'%n)
     if a and all(a[k]==d[k] for k in ('kind','num','season','episode')) and vis('Control.HasFocus(%d)'%n)and allowed():call('Action(Select)');return True
     return False
  return False

def auto():
 try:cpus=len(os.sched_getaffinity(0))
 except (AttributeError,OSError):cpus=os.cpu_count()
 return eco(get('System.Memory(total)'),cpus,get('System.Memory(free)'))
def coldkey():
 return digest(('ranked14',who,get('Skin.String(POVILWidget_movies_1_path)'),get('System.Language'),vis('Skin.HasSetting(StudioPrivacy)')))
def thumb(path):
 if not isinstance(path,str) or not re.fullmatch(r'[a-f0-9]/[a-f0-9]{8}\.(?:png|jpg)',path):return ''
 try:
  base=root/'Thumbnails';file=base/path
  if not file.is_file()or file.resolve()!=base.resolve()/path:return ''
  return 'special://profile/Thumbnails/'+path
 except (OSError,ValueError,RuntimeError):return ''
def restore(low,key):
 if count(5011) or not vis('Skin.HasSetting(StudioPreview)'):return
 old=load(store/'last-home.json',2400)
 if old.get('key')!=coldkey() or not isinstance(old.get('ts'),(int,float)) or not 0<=time.time()-old['ts']<7200:return
 if vis('System.AddonIsEnabled(plugin.program.kodipovilwizard)'):
  current=load(root/'addon_data/plugin.program.kodipovilwizard/community_top.json',32000).get('movie')
  if old.get('source')!='build' or not isinstance(current,list) or len(current)<5 or old.get('members')!=digest(current[:5]):return
 pictures=old.get('art')
 if not isinstance(pictures,list)or len(pictures)!=5:return
 paths=list(map(thumb,pictures))
 if not all(paths) or len(set(paths))!=5:return
 backdrop='' if low else thumb(old.get('bg'))
 logo=thumb(old.get('logo')) if backdrop else ''
 if not allowed() or p('studio.session')!=key or count(5011):return
 for j,path in enumerate(paths):setp('studio.last'+str(j),path)
 if old.get('source')in ('build','trakt'):setp('studio.weekly',old['source'])
 if backdrop:setp('studio.backdrop',backdrop)
 if logo:setp('studio.logo',logo)
 if same() and not child() and p('studio.session')==key:setp('studio.preview','1')
def remember(low,key):
 if count(5011)!=10 or vis('Container(5011).IsUpdating') or not vis('Skin.HasSetting(StudioPreview)') or not allowed():return False
 db=max((root/'Database').glob('Textures*.db'),key=lambda f:int('0'+''.join(filter(str.isdigit,f.stem))),default=None)
 if not db:return False
 urls={};ids={};bg=logo=''
 for j in range(10):
  e=prefix(5011,j);n=seconds(get(e+'Property(povil_rank)'))
  if not 1<=n<=5:continue
  uri=imageurl(get(e+'Art(poster)'))
  if not uri or n in urls:return False
  urls[n]=uri;ids[n]=get(e+'UniqueID(tmdb)')
  if n==1 and not low:
   bg=imageurl(get(e+'Art(fanart)'));logo=imageurl(get(e+'Art(povil_logo)'))
 if len(urls)!=5 or len(set(urls.values()))!=5:return False
 query=list(urls.values())+[uri for uri in (bg,logo)if uri]
 hits=dict(rows(db,'SELECT url,cachedurl FROM texture WHERE url IN ('+','.join('?'for _ in query)+')',query))
 files=[hits.get(urls[n],'')for n in sorted(urls)]
 if not all(thumb(k)for k in files):return False
 landscape=hits.get(bg,'')
 source=''
 if not vis('Container(5011).IsUpdating'):
  if vis('System.AddonIsEnabled(plugin.program.kodipovilwizard)')and p('povil.community.movie')=='1':
   members=load(root/'addon_data/plugin.program.kodipovilwizard/community_top.json',32000).get('movie',[])
   if isinstance(members,list) and [str(x)for x in members[:5]]==[ids[n]for n in range(1,6)]:source='build'
  else:source='trakt'
 record=dict(key=coldkey(),art=files,source=source,members=digest(members[:5]) if source=='build' else '',bg=landscape if thumb(landscape)else '',logo=hits.get(logo,'') if thumb(hits.get(logo,''))else '')
 if not same() or child()or p('studio.session')!=key or not vis('Skin.HasSetting(StudioPreview)'):return False
 old=load(store/'last-home.json',2400)
 if all(old.get(k)==v for k,v in record.items())and isinstance(old.get('ts'),(int,float))and 0<=time.time()-old['ts']<600:return True
 return bool(save(store/'last-home.json',dict(record,ts=int(time.time()))))
def context23():
 from types import SimpleNamespace
 return SimpleNamespace(**globals())
def forget_preview():
 if not same()or vis('Skin.HasSetting(StudioPreview)'):return
 import velocity23
 velocity23.erase(context23())
 for k in ('preview','last0','last1','last2','last3','last4','backdrop','logo','weekly'):home.clearProperty('studio.'+k)
 try:
  f=store/'last-home.json'
  if f.is_file()and f.resolve()==root.resolve()/'addon_data'/skin/'last-home.json':f.unlink()
 except OSError:note('לא ניתן היה למחוק את התצוגה השמורה')
def chart_update(key,tab):
 kind,n={'movies':('movie',5011),'tv':('tv',5021)}[tab]
 if p('povil.community.'+kind)!='1':return
 if count(n)!=10 or vis('Container(%d).IsUpdating'%n) or not vis('System.AddonIsEnabled(plugin.program.kodipovilwizard)'):return
 target=store/'charts.json'
 current=load(root/'addon_data/plugin.program.kodipovilwizard/community_top.json',32000)
 entries=chart(current.get(kind))
 if not entries:return
 # Verify all positions against the source, including when a provider falls back.
 pairs={}
 for j in range(10):
  ref=prefix(n,j)
  pairs[get(ref+'Property(povil_rank)')]=get(ref+'UniqueID(tmdb)')
 if [pairs.get(str(j))for j in range(1,11)]!=entries:return
 raw=load(target,2800)
 stamp=current.get(kind+'_at',current.get('at'))
 # Use the same complete public pair as the arrows even if this tab
 # wasn't visible during the previous refresh.
 previous=current.get(kind+'_previous')
 if not isinstance(previous,dict) or not chart(previous.get('ids')):previous={} if current.get(kind+'_shared') else raw.get(kind)
 version=roll_chart(previous,entries,stamp,int(time.time()))
 if not version or not same() or child() or p('studio.session')!=key:return
 if version!=raw.get(kind):
  data={kind:version}
  other='tv' if kind=='movie' else 'movie'
  last=raw.get(other)
  if isinstance(last,dict):
   snapshot=roll_chart(last,last.get('ids'),last.get('at'),int(time.time()))
   if snapshot:data[other]=snapshot
  save(target,data)
 token='studio.chart.'+kind
 if p('studio.session')!=key or child()or not same():return
 # Precompute the visible ten once. Fast horizontal scrolling stays native.
 saved=digest((version,kind,current.get(kind+'_shared')))
 if p(token)==saved:return True
 home.clearProperty(token)
 if version.get('before'):
  label='מהדירוג הקודם'
  if current.get(kind+'_shared'):
   label='מאז סוף '+time.strftime('%d.%m',time.gmtime(version['since']))
  setp(token+'.date',label)
  for pos,ident in enumerate(entries,1):
   keyname=token+'.'+str(pos)
   delta=movement(version,ident,pos)
   setp(keyname,ident if delta else '')
   if delta:
    setp(keyname+'.label',describe_move(delta))
    symbol='rise' if delta.startswith('up')else 'fall' if delta.startswith('down')else 'mark'
    setp(keyname+'.icon','povil/studio/'+symbol+('' if symbol=='mark'else '15')+'.png')
  if p('studio.session')==key and same()and not child():setp(token,saved)
 return True
def watch():
 if not same():return
 key=digest(str(who)+str(time.monotonic()))
 setp('studio.session',key)
 for k in ('id51','finish51','air32','ahead','preview','remain','eta','rank','tint','hint','due','next','color'):
  home.clearProperty('studio.'+k)
 weak=auto()and not vis('Skin.HasSetting(StudioForceFull)')
 fixed=weak or vis('Skin.HasSetting(Onyx2LowMotion)')
 adaptive=not fixed and not vis('Skin.HasSetting(StudioForceFull)')
 import velocity23
 boost=velocity23.Governor(adaptive and bool(p('studio.throttle')))
 low=fixed or boost.light
 pressure=fixed or boost.busy
 setp('studio.busy41','1' if pressure else '')
 setp('studio.eco','1'if low else '')
 setp('studio.tint',gold)
 if not allowed():
  if key==p('studio.session'):home.clearProperty('studio.session')
  return
 # An already saved build chart is usable even if the Wizard service
 # is still starting. Reuse this home observer, never wait for a download.
 if vis('System.AddonIsEnabled(plugin.program.kodipovilwizard)') and (not p('povil.community.movie') or not p('povil.community.tv')):
  saved=load(root/'addon_data/plugin.program.kodipovilwizard/community_top.json',32000)
  for kind in ('movie','tv'):
   ids=saved.get(kind)
   if isinstance(ids,list) and len({i for i in ids if type(i)is int and 0<i<100000000})>=5 and not p('povil.community.'+kind) and same() and not child():
    setp('povil.community.'+kind,'1')
 if p('povil.tab')in ('','movies'):restore(low,key)
 helper=context23()
 preview23=vis('Skin.HasSetting(StudioPreview)') and p('povil.tab')in ('','movies','tv')
 restored=set()
 ahead=velocity23.LookAhead()
 if preview23:
  first_tab=p('povil.tab') or 'movies'
  velocity23.restore(helper,first_tab,key)
  restored.add(first_tab)
 attempts={};tick23=0;next23=0
 last='';prev='';cache={};begin=time.monotonic();stable=begin
 pending=vis('Skin.HasSetting(StudioPreview)');nexttry=begin+1.2;tries=0
 ping=begin;home.clearProperty('studio.ping')
 dirty=False;observed='';seen_tab='';deadline=.165 if not low else .24
 sampled=begin;lag=0
 while not mon.waitForAbort(deadline):
  if mon.abortRequested() or p('studio.session')!=key:break
  if not vis('Window.IsActive(home) + !Player.HasVideo') or child():break
  now=time.monotonic()
  lag=max(lag,now-sampled-deadline)
  sampled=now
  if now-begin>30:break
  if vis('System.HasActiveModalDialog'):
   if key==p('studio.session'):home.clearProperty('studio.ahead')
   break
  if now-ping>.76:
   if not same():break
   if p('studio.ping'):
    if now-ping>1.45:break
   else:
    setp('studio.ping',key);ping=now
  if p('studio.preview')and (now-begin>2.8 or count(5011)>0):home.clearProperty('studio.preview')
  tab=p('povil.tab')
  if adaptive and now-begin>0.75 and now>=tick23 and not vis('System.HasActiveModalDialog'):
   tick23=now+.31
   measured=boost.sample(get('System.FPS'),lag);lag=0
   if pressure!=boost.busy:
    pressure=boost.busy
    setp('studio.busy41','1' if pressure else '')
    if pressure:home.clearProperty('studio.ahead')
   if measured!=low:
    low=measured;deadline=.24 if low else .165
    setp('studio.eco','1' if low else '')
    setp('studio.throttle','1' if low else '')
    if low:
     home.clearProperty('studio.ahead');home.clearProperty('studio.color');setp('studio.tint',gold)
  if preview23 and tab in velocity23.ROWS and tab not in restored:
   velocity23.restore(helper,tab,key);restored.add(tab)
  if preview23 and tab in velocity23.ROWS and now>=next23 and now-stable>(1.45 if pressure else .73) and attempts.get(tab,0)<2:
   next23=now+.62
   if count(velocity23.ROWS[tab])>4:
    attempts[tab]=2 if velocity23.remember(helper,tab,key)else attempts.get(tab,0)+1
  if pending:
   if tab!='movies' or now-begin>5.8:
    pending=False
   elif now>=nexttry and now-stable>(1.12 if pressure else .55):
    # The first visit can fill the artwork database after the first two attempts.
    # Only inspect the active profile and only while its home screen is idle.
    tries+=1
    pending=vis('Skin.HasSetting(StudioPreview)') and not remember(low,key) and tries<3
    nexttry=now+(1.45 if tries==1 else 1.85)

  if tab not in ('movies','tv','continue'):break
  # During a scroll read the skin's already-computed ratings key. Only request
  # URL, metadata or artwork after focus has stayed on a single item.
  marker=get('Control.GetLabel(9817)')
  label=active()
  token=(tab,label,get(label+'FolderPath') if tab=='continue' else marker or get(label+'Label'))
  if token!=prev:
   stable=now;prev=token;last=''
   if preview23 and not pressure and not low and tab in ('movies','tv'):
    ahead.step(tab,seconds(get(label+'Property(povil_rank)')))
   if p('studio.ahead'):home.clearProperty('studio.ahead')
   if dirty:
    for k in ('id51','finish51','air32','remain','eta','color'):home.clearProperty('studio.'+k)
    setp('studio.tint',gold);dirty=False
   continue
  if preview23 and not pressure and not low and tab in ('movies','tv') and not pending and now-stable>.38 and not vis('System.HasActiveModalDialog'):
   ahead.prefetch(helper,ahead.candidate(low,now-stable),key)
  if token==last:
   if now-stable>(3.9 if pressure and adaptive else 1.86) and not p('studio.preview')and not pending:break
   continue
  if now-stable<(.16 if tab=='continue' else .325):continue
  # Leave row creation, focus and scrolling ahead of optional tint and chart work.
  if tab in ('movies','tv') and now-stable<1.12:
   first=5012 if tab=='movies'else 5022
   if p('povil.deep.'+tab) and vis('Container(%s).IsUpdating | Container(%s).IsUpdating'%(first,first+1)):continue
  observed=marker;seen_tab=tab
  d=title(label)
  if not d:
   if now-stable>1.05 and not p('studio.preview') and not pending:break
   continue
  last=token
  if not allowed():break
  if tab in ('movies','tv')and not cache.get('seen_'+tab):cache['seen_'+tab]=chart_update(key,tab)
  dirty=True
  remaining=d['duration']
  if tab=='movies' and d['kind']=='movie' and 0<remaining<36000:
   setp('studio.finish51',time.strftime('%H:%M',time.localtime(time.time()+remaining)))
   setp('studio.id51',d['num'])
  if tab=='continue':
   setp('studio.of',token[2]);apply_catalog([d],pov/'metacache.db');duration=remaining=d['duration']
   if d['kind']=='episode' and not vis('Skin.HasSetting(StudioPrivacy)'):
    import shelf21
    if 'dates'not in cache:
     ids=[d['num']]
     for cid in (5101,5102):
      for j in range(min(12,count(cid))):
       ids.append(get(prefix(cid,j)+'UniqueID(tmdb)'))
     cache['dates']=shelf21.schedules(pov,ids)
    entry=cache['dates'].get(d['num'],{})
    event=entry.get('recent')or entry.get('next')
    if event and shelf21.pin_key(d)not in shelf21.hidden(helper) and active()==label and get(label+'FolderPath')==token[2] and allowed():setp('studio.air32',event)
   if d['kind']=='movie':
    r=rows(pov/'watched.db',"SELECT curr_time FROM progress WHERE db_type='movie' AND media_id=? LIMIT 1",(d['num'],))
    if r and seconds(r[0][0]):remaining-=seconds(r[0][0])
    else:remaining-=duration*d['pct']//100
   else:remaining-=duration*d['pct']//100
   if 0<remaining<duration:
    setp('studio.remain','נשארו %d דקות'%math.ceil(remaining/60))
    setp('studio.eta','מסיימים ב־'+time.strftime('%H:%M',time.localtime(time.time()+remaining)))
  if not pressure and not low and not vis('Skin.HasSetting(StudioNoTint)'):
   from poster21 import cached
   uri=imageurl(d['poster'])
   if uri and uri not in cache:
    if len(cache)>=96:cache.clear()
    cache[uri]=cached(root,uri)
   if cache.get(uri) and token==(p('povil.tab'),active(),get(label+'FolderPath') if tab=='continue' else get('Control.GetLabel(9817)') or get(label+'Label'))and same() and not child():
    setp('studio.tint',cache[uri]);setp('studio.color','1')
 if not mon.abortRequested() and key==p('studio.session'):
  if observed:setp('studio.asked',observed);setp('studio.tab',seen_tab)
  for k in ('ahead','ping','preview','backdrop','logo','weekly','session'):home.clearProperty('studio.'+k)
  for j in range(5):home.clearProperty('studio.last'+str(j))


class TimeBoard(xbmcgui.WindowXMLDialog):
 def setup(self,items,limit):
  self.groups=time_groups(items)
  self.index=preferred_slot(self.groups,limit)
  self.choice=None
 def onInit(self):
  self.setFocusId(4411);self.paint()
 def paint(self):
  if not same() or child():self.close();return
  show=self.setProperty
  now=time.time()
  for i,num in enumerate(SLOTS):
   show('time'+str(i),'ללא הגבלה' if not num else 'עד %d דקות'%num)
   show('num'+str(i),'%02d'%len(self.groups[num]))
   show('on'+str(i),'1'if i==self.index else '')
  minutes=SLOTS[self.index]
  items=self.groups[minutes]
  show('limit','סיום עד  '+finish(minutes*60,now)if minutes else 'כל ההצעות')
  top=items[0] if items else {}
  show('bg',top.get('bg',''))
  show('headline',top.get('title','אין התאמה בזמן הזה'))
  show('long','1' if len(top.get('title',''))>26 else '')
  show('empty',''if items else '1')
  duration=top.get('remain',0)
  if items:
   hint='הצעה ראשונה'
   if duration:hint+='    ·    %d דקות    ·    מסיימים ב־'%math.ceil(duration/60)+finish(duration,now)
  else:
   earliest=next((s for s in SLOTS if s>minutes and self.groups[s]),None)
   hint='נסו עד %d דקות כדי לראות הצעות'%earliest if earliest else 'נסו ללא הגבלה או שנו את הסוגה'
  show('hint',hint)
  for i in range(4):
   d=items[i] if i<len(items)else {}
   show('img'+str(i),d.get('poster',''))
   show('dur'+str(i),('%d דקות'%math.ceil(d['remain']/60))if d.get('remain')else '')
 def pick(self):
  if not same()or child():self.close();return
  t=SLOTS[self.index]
  if t and not self.groups[t]:
   self.index=next((j for j,m in enumerate(SLOTS)if m>t and self.groups[m]),0)
   self.paint();return
  self.choice=t;self.close()
 def onAction(self,a):
  k,touch=media_key(self,a)
  if not k:return
  k=vertical_key(k,touch)
  if k in (9,10,92,216) or not same()or child():self.close();return
  if k==7:self.pick();return
  if k in (1,2,3,4,5,6):
   self.index=(self.index+{1:1,2:-1,3:-1,4:1,5:-3,6:3}[k])%len(SLOTS)
   self.paint()
 def onClick(self,k):
  if getattr(self,'_drag44',None) and self._drag44.active:return
  if getattr(self,'_guard44',0)>0 and k not in (4550,4701,4499,4681):
      if __import__('time').monotonic()<self._guard44:return
  if k==4979:
   import studio_core21
   studio_core21.search_board(self);return
  if k==4550:self.close()
  elif 4500<=k<=4507:self.index=k-4500;self.pick()



class Desk(xbmcgui.WindowXMLDialog):
 def setup(self,kind,mode,source,profile,seed=None):
  self.kind=kind;self.mode=mode;self.source=source;self.profile=profile;self.seed=seed
  self.delay=0;self.bygenre='';self.slot=0;self.focus=0;self.result=None
  self.pair=[];self.first=None;self.gate=False;self.winner=None;self.limit=0;self.miss=False
  self.refresh()
 def refresh(self):
  self.items=picks(self.source,self.profile,self.limit,self.mode,self.seed if self.mode=='related' else None)
  if self.bygenre:self.items=[d for d in self.items if self.bygenre in d['genres']]
  self.slot=0
 def onInit(self):
  self.setFocusId(4411);self.paint()
 def paint(self):
  if child()or not same():self.close();return
  setv=self.setProperty
  mode=self.mode
  if mode=='pair':
   title='ערב זוגי'
   desc='הבחירה השנייה' if self.first is not None else 'הבחירה הראשונה'
   action='סיום בחירה'
  else:
   title={'taste':'במיוחד בשבילכם','continue':'ממשיכים הערב','related':'באותו סגנון','he':'עברית זמינה','channel':'הערוץ שלי'}[mode]
   desc={'taste':'לפי ההיסטוריה המקומית'if self.profile[1]else 'הצעות כלליות, עד שנכיר את הטעם שלכם','continue':'לפי הזמן שנותר לצפייה','related':'לפי הסגנון של מה שבחרתם','he':'לפי המידע השמור במכשיר','channel':'רשימת צפייה אישית לפי הסדר שבחרתם'}[mode]
   action='בחירת סדרה'if self.kind=='tvshow'else 'ניגון'
  setv('heading',title);setv('byline',desc)
  setv('gate','1' if self.gate else '')
  setv('win','1'if self.winner else '')
  total=len(self.items)
  current=self.winner or (self.items[self.slot]if total else {})
  if self.gate:current={}
  if mode=='pair':
   number=len(self.pair)
   setv('byline',desc+'    ·    '+('סמנו לפי מה שהכי בא לכם' if not number else 'סימנתם אחד' if number==1 else 'סימנתם %d'%number))
  if mode=='pair' and not self.gate and not self.winner:
   if self.limit:setv('byline',desc+'    ·    עד %d דקות    ·    סומנו %d'%(self.limit,number))
   if self.bygenre:setv('byline',desc+'    ·    '+self.bygenre+'    ·    סומנו %d'%number)
  if self.winner:
   setv('heading','הסדרה שלכם לערב הזה' if self.kind=='tvshow'else 'הסרט שלכם לערב הזה')
   setv('byline','בחירה משותפת אחת' if total==1 else '%d בחירות משותפות'%total)
  setv('many','1' if self.winner and total>1 else '')
  setv('shared',('%02d   /   %02d'%(self.slot+1,total)) if self.winner else '')
  setv('handoff','אין הפעם בחירה משותפת' if self.miss else 'מעבירים את השלט')
  setv('handhint','אפשר לנסות סבב נוסף או ללחוץ על חזרה כדי לצאת.' if self.miss else 'בסוף תראו רק את מה ששניכם בחרתם.')
  setv('handbutton','סבב חדש' if self.miss else 'המשך לבחירה השנייה')
  if self.gate:setv('byline','')
  setv('headline',current.get('series')or current.get('title','')or ('מעבירים את השלט'if self.gate else 'לא מצאנו משהו מתאים'))
  setv('bg',current.get('bg','') or '');setv('poster',current.get('poster',''))
  called=lambda x:dict(x,title=x.get('series')or x.get('title',''))
  about(setv,called(current) if current else None,[called(x) for x in self.items[self.slot+1:self.slot+3]])
  dur=current.get('remain',0)
  tag=' · '.join(v for v in [current.get('year'),(' / '.join(current.get('genres',[])[:2])),('%d דקות'%math.ceil(dur/60))if dur else '']if v)
  setv('meta',tag);setv('index',('%02d    /    %02d'%(self.slot+1,total))if total and not self.gate else '')
  why=current.get('reason','')
  if self.limit and mode in ('taste','related','continue','he'):
   setv('byline',('%d מתאימים'%total if total!=1 else 'אחד מתאים')+'   ·   עד %d דקות'%self.limit)
  if not current:why='אפשר לשנות את מגבלת הזמן או לחזור כשהשורות נטענות.'
  if not total and mode=='he':why='עוד לא יודעים אם יש להם כתוביות בעברית.'
  if self.gate:why=''
  if self.winner:
   why='הבחירה המשותפת המובילה' if not self.slot and total>1 else 'שניכם בחרתם בזה'
   setv('index','')
   if self.kind=='movie'and dur>0:why+='    ·    מסיימים ב־'+finish(dur,time.time())
  setv('why',why)
  setv('he',current.get('he','')if mode!='he'else '')
  opts=[('taste','בשבילי'),('time','עד %d דק׳'%self.limit if self.limit else 'זמן פנוי'),('pair','ערב זוגי'),('he','עברית'),('channel','הערוץ שלי')]
  if self.kind=='tvshow':opts=[('taste','בשבילי'),('genre',self.bygenre or 'סוגה'),('pair','ערב זוגי'),('he','עברית')]
  if self.kind=='continue':opts=[('time','עד %d דק׳'%self.limit if self.limit else 'זמן פנוי'),('genre',self.bygenre or 'סוגה')]
  if mode=='channel':action='תכנון הערב';opts[0]=('taste','בשבילי');opts[1]=('genre',self.bygenre or 'סוגה')
  if mode=='pair':
   opts=[('done','סיום בחירה'),('taste','יציאה')]
   action='הסרה' if current.get('num')in self.pair else 'בחירה'
  if self.gate:action='';opts=[]
  if self.winner:opts=[('pair','סבב חדש')];action='בחירת עונה'if self.kind=='tvshow'else 'ניגון'
  self.opts=opts
  self.focus=min(self.focus,len(opts))
  for j in range(5):
   setv('name%d'%j,opts[j][1] if j<len(opts)else '')
   setv('on%d'%j,'1' if j<len(opts) and self.focus==j+1 else '')
   setv('active%d'%j,'1' if j<len(opts) and mode==opts[j][0] else '')
  setv('button',action);setv('cards','1'if self.focus==0 else '')
  setv('guide',''if self.winner else 'למעלה לסיום הבחירה   ·   אישור לסימון' if mode=='pair'and not self.winner else 'למעלה לאפשרויות   ·   אישור לפתיחה')
  if self.winner:
   base=max(0,min(self.slot-2,total-5))
   self.matchbase=base
   for j in range(5):
    item=self.items[base+j] if base+j<total else {}
    setv('pick%d'%j,item.get('poster','') if total>1 else '')
    setv('picked%d'%j,'1' if self.slot==base+j else '')
  for j in range(6):
   ix=self.slot+j
   it=self.items[ix] if ix<total and not self.gate and not self.winner else {}
   setv('img%d'%j,it.get('poster',''));setv('cap%d'%j,it.get('series')or it.get('title',''))
   setv('check%d'%j,'1'if it and it['num'] in self.pair else '')
 def choose(self,kind):
  if kind=='he':
   import board43,evidence43
   u=context23()
   board43.show(u,0,'',[0],self.source)
   if not allowed():self.close();return
   info=evidence43.mapped(u,self.source)
   for item in self.source:item['he']=evidence43.inspect(info,item)
   self.paint()
   return
  if kind=='time':
   pool=picks(self.source,self.profile,0,self.mode,self.seed if self.mode=='related'else None)
   if self.bygenre:pool=[d for d in pool if self.bygenre in d['genres']]
   window=TimeBoard('OnyxDuration12.xml',tr('special://skin/'),'Default','1080i')
   window.setup(pool,self.limit);window.doModal();result=window.choice;del window
   if result is None:return
   self.limit=result
  elif kind=='genre':
   values=sorted(set(g for d in self.source for g in d['genres']))
   n=xbmcgui.Dialog().select('בחירת סוגה',['כל הסוגות']+values)
   if n<0:return
   self.bygenre=values[n-1]if n else ''
  elif kind=='done':
   if not self.pair:note('סמנו לפחות אחד');return
   if self.first is None:
    self.first=list(self.pair);self.pair=[];self.gate=True;self.focus=0;self.slot=0
   else:
    win=match(self.first,self.pair)
    self.first=None;self.pair=[];self.slot=0;self.focus=0
    if not win:
     self.miss=True;self.gate=True
    else:
     by_id={d['num']:d for d in self.items}
     self.items=[by_id[n] for n in win]
     self.winner=self.items[0]
   self.paint();return
  else:
   self.mode=kind;self.pair=[];self.first=None;self.winner=None;self.gate=False;self.miss=False
   if kind!='pair':self.bygenre=''
   if kind=='pair':
    for j in range(5):
     self.setProperty('pick%d'%j,'');self.setProperty('picked%d'%j,'')
   if kind=='channel':self.limit=0
  self.refresh();self.focus=0 if self.items else 1;self.paint()
 def select(self):
  if self.gate:
   if self.miss:self.choose('pair')
   else:self.gate=False;self.paint()
   return
  if self.focus:return self.choose(self.opts[self.focus-1][0])
  if not self.items:self.focus=1;self.paint();return
  d=self.items[self.slot]
  if self.mode=='pair'and not self.winner:
   if d['num']in self.pair:self.pair.remove(d['num'])
   else:self.pair.append(d['num'])
   self.paint();return
  self.result=self.items[self.slot:]+self.items[:self.slot]if self.mode=='channel'else [d];self.close()
 def hold(self,a):
  if self.gate or not self.items or not allowed():return
  base=self.matchbase if self.winner else self.slot
  n=held_slot(self,a,4760 if self.winner else 4600,5 if self.winner else 6,self.slot-base if not self.focus else -1)
  if not 0<=n<len(self.items)-base:return
  self.slot=base+n;self.focus=0
  if self.winner:self.winner=self.items[self.slot]
  self.paint()
  media_menu(context23(),self.items[self.slot],self.select)
 def onAction(self,a):
  key,touch=media_key(self,a)
  if not key:return
  if touch is not None and key in (1,2):
   if 150<=touch<290 and not self.focus and not self.winner:self.focus=1
   elif touch>=550 or self.winner:self.focus=0
  if key in (9,10,92,216) or not same()or child():self.close();return
  if key==7:self.select();return
  if self.gate:return
  if key in (3,4):self.focus=(1 if key==3 else 0)
  elif key in (1,2,5,6):
   step=1 if key in (1,6) else -1
   if self.focus:self.focus=max(1,min(len(self.opts),self.focus+step))
   elif self.items:
    self.slot=max(0,min(len(self.items)-1,self.slot+step*(5 if key>4 else 1)))
    if self.winner:self.winner=self.items[self.slot]
  else:return
  self.paint()
 def onClick(self,k):
  if getattr(self,'_drag44',None) and self._drag44.active:return
  if getattr(self,'_guard44',0)>0 and k not in (4550,4701,4499,4681):
      if __import__('time').monotonic()<self._guard44:return
  if k==4979:
   import studio_core21
   studio_core21.search_board(self);return
  if child() or not same():self.close();return
  if self.gate:
   if k==4702:self.select()
   elif k==4701:self.close()
   return
  if self.winner:
   if k==4750:self.focus=0;self.select()
   elif k==4751:self.choose('pair')
   elif k==4701:self.close()
   elif 4760<=k<=4764 and self.matchbase+k-4760<len(self.items):
    self.slot=self.matchbase+k-4760;self.winner=self.items[self.slot];self.focus=0;self.paint()
   return
  if 4500<=k<=4504 and k-4500<len(self.opts)and not self.gate:self.choose(self.opts[k-4500][0])
  elif 4600<=k<=4605 and not self.gate:
   if k==4600:self.focus=0;self.select()
   elif self.slot+k-4600<len(self.items) and not self.winner:self.slot+=k-4600;self.focus=0;self.paint()
  elif k==4700 or (k==4702 and self.gate):self.focus=0;self.select()
  elif k==4701:self.close()

class Program(xbmcgui.WindowXMLDialog):
 slots=(0,90,120,180,240,300)
 kinds={'all':'הכול','movie':'סרטים','episode':'פרקים'}
 def setup(self,pool):
  self.orig=list(pool);self.pool=list(pool);self.focus=0;self.sel=0;self.limit=0
  self.filters=['all','movie','episode'] if len({d['kind']for d in pool})>1 else [pool[0]['kind']]
  self.filter=0;self.result=[];self.refresh()
 def refresh(self):
  self.items=schedule(self.pool,self.slots[self.limit],self.filters[self.filter])
  self.sel=0
  if not self.items:self.focus=1
 def onInit(self):self.setFocusId(4411);self.paint()
 def paint(self):
  if child()or not same():self.close();return
  put=self.setProperty
  length=len(self.items);now=time.time();total=0;budget=self.slots[self.limit]
  put('empty',''if length else '1')
  put('summary','סרט או סדרה אחת' if length==1 else '%d סרטים וסדרות'%length)
  keys=['התחלת צפייה',('עד %d דק׳'%budget)if budget else 'ללא הגבלת זמן',
        self.kinds[self.filters[self.filter]] if len(self.filters)>1 else 'ערבוב','איפוס']
  for n,key in enumerate(keys):
   put('key'+str(n),key);put('on'+str(n),'1'if self.focus==n else '')
  for n in range(5):
   j=str(n);d=self.items[n]if n<length else None
   put('hot'+j,'1' if self.focus<0 and self.sel==n else '')
   put('name'+j,(d.get('series')or d['title']) if d else '');put('poster'+j,d.get('poster','')if d else '')
   if not d:continue
   t=now+total;clock=time.strftime('%H:%M',time.localtime(math.ceil(t/60)*60 if total else t))
   put('time'+j,clock)
   duration='%d דק׳'%math.ceil(d['remain']/60)
   typ='עונה %d  ·  פרק %d'%(d['season'],d['episode']) if d['kind']=='episode'else 'סרט'
   put('tag'+j,typ+('  ·  נותרו ' if d.get('elapsed') or d.get('duration',0)>d['remain'] else '  ·  ')+duration)
   total+=d['remain']
  current=self.items[self.sel] if length else {}
  put('bg',current.get('bg',''));put('title',current.get('series')or current.get('title',''))
  put('detail','  ·  '.join(str(x)for x in [current.get('year'),' / '.join(current.get('genres',[])[:2]),current.get('he')]if x))
  put('status',('פותח את הערב' if not self.sel else 'בהמשך הערב')if length else '')
  minutes=math.ceil(total/60)
  duration=('%d שעות ו־%d דקות'%divmod(minutes,60) if minutes%60 else '%d שעות'%(minutes//60))if minutes>=180 else '%d דקות'%minutes
  tomorrow=time.localtime(now).tm_yday!=time.localtime(now+total).tm_yday
  put('finish',(duration+'   ·   סיום '+('מחר ' if tomorrow else '')+'בסביבות '+finish(total,now))if length else '')
  put('guide',('אישור להעברה לראש הרשימה   ·   שמאלה להסרה' if self.focus<0 else
      ['למטה לעריכת הסדר   ·   עצירת הניגון תסיים את הרצף','אישור לשינוי משך הערב','אישור להחלפת הסינון'if len(self.filters)>1 else 'אישור לערבוב סדר הצפייה','אישור לשחזור הרשימה'][self.focus]))
 def select(self):
  if self.focus<0:
   d=self.items[self.sel];self.pool.remove(d);self.pool.insert(0,d);self.focus=0
  elif self.focus==0:
   if not self.items:note('הרשימה ריקה');return
   self.result=list(self.items);self.close();return
  elif self.focus==1:self.limit=(self.limit+1)%len(self.slots)
  elif self.focus==2:
   if len(self.filters)>1:self.filter=(self.filter+1)%len(self.filters)
   else:
    import random
    random.shuffle(self.pool)
  else:self.pool=list(self.orig);self.limit=0;self.filter=0
  self.refresh();self.paint()
 def hold(self,a):
  if not self.items or not allowed():return
  n=held_slot(self,a,4600,min(5,len(self.items)),self.sel if self.focus<0 else -1)
  if not 0<=n<len(self.items):return
  self.sel=n;self.focus=-1;self.paint()
  media_menu(context23(),self.items[n],None)
 def onAction(self,a):
  k,touch=media_key(self,a)
  if not k:return
  if touch is not None and k in (1,2):
   if 130<=touch<255 and self.focus<0:self.focus=0
   elif self.focus<0 or (touch>=255 and self.items):
    if self.focus>=0:self.focus=-1
    k=vertical_key(k,touch)
  if k in (9,10,92,216)or child()or not same():self.close();return
  if k==7:self.select();return
  if self.focus>=0:
   if k in (1,2):self.focus=(self.focus+(1 if k==1 else -1))%4
   elif k in (3,4) and self.items:self.focus=-1;self.sel=0 if k==4 else len(self.items)-1
   else:return
  elif k in (3,4):
   self.sel+=1 if k==4 else -1
   if not 0<=self.sel<len(self.items):self.sel=0;self.focus=0
  elif k==1:
   self.pool.remove(self.items[self.sel]);prior=self.sel;self.refresh()
   if self.items:self.sel=min(prior,len(self.items)-1)
   elif not self.pool:self.focus=3
  elif k==2:self.focus=0
  else:return
  self.paint()
 def onClick(self,k):
  if getattr(self,'_drag44',None) and self._drag44.active:return
  if getattr(self,'_guard44',0)>0 and k not in (4550,4701,4499,4681):
      if __import__('time').monotonic()<self._guard44:return
  if k==4979:
   import studio_core21
   studio_core21.search_board(self);return
  if k==4550 or child()or not same():self.close();return
  if 4500<=k<=4503:self.focus=k-4500;self.select()
  elif 4600<=k<4600+len(self.items):
   if self.focus==-1 and self.sel==k-4600:self.select()
   else:self.focus=-1;self.sel=k-4600;self.paint()

def program(pool):
 if not allowed():return
 if not schedule(pool):note('עוד לא יודעים כמה זמן נמשך מה שבשורות');return
 window=Program('OnyxProgram13.xml',tr('special://skin/'),'Default','1080i')
 window.setup(pool);window.doModal();queue=window.result;del window
 if not queue or not allowed():return
 q='להתחיל עם '+clean((queue[0].get('series')+'  ·  ' if queue[0].get('series') else '')+queue[0]['title'])+'?'
 if len(queue)>1:q+='[CR]הבא יתחיל לבד. עצירה תסיים את הרצף.'
 if xbmcgui.Dialog().yesno('הערוץ שלי',q)and allowed():sequence(queue)

def evening():
 if not allowed():return
 items=catalog('continue')
 if not items:note('אין עדיין סרטים או פרקים בהמשך צפייה');return
 pool=picks(items,history(pov),mode='continue')
 pool.sort(key=lambda x:bool(x.get('nextup')))
 program(pool)


def run_desk(kind,mode):
 if not allowed():return
 items=catalog(kind)
 if not items:note('השורות עוד לא נטענו');return
 seed=title(active()) if mode=='related'else None
 profile=history(pov)
 if not allowed():return
 dialog=Desk('OnyxStudio11.xml',tr('special://skin/'),'Default','1080i')
 dialog.setup(kind,mode,items,profile,seed)
 dialog.doModal();selection=dialog.result;channel=dialog.mode=='channel';del dialog
 if not selection or not allowed():return
 if channel:program(selection)
 else:open_item(selection[0])
def sequence(queue):
 # Only a natural end advances. Stop, failed start, timeout, profile change, or a different video cancel.
 class Session(xbmc.Player):
  def onPlayBackEnded(self):self.finished=True
  def onPlayBackStopped(self):self.cancelled=True
  def onPlayBackError(self):self.cancelled=True
 def matches(item):
  if p('povil.tr.on') or get('VideoPlayer.UniqueID(tmdb)')!=item['num']:return False
  try:
   tag=player.getVideoInfoTag()
   if tag.getMediaType()!=item.get('kind','movie'):return False
   if item.get('kind')=='episode':
    return tag.getSeason()==item['season'] and tag.getEpisode()==item['episode']
   return True
  except (AttributeError,RuntimeError):return False
 player=Session()
 if player.isPlaying():note('יש לעצור את הניגון הנוכחי לפני פתיחת ערוץ');return
 for item in queue:
  if not allowed()or player.isPlaying():break
  player.finished=False;player.cancelled=False;started=False
  if open_item(item) is False:return
  deadline=time.monotonic()+75
  while not mon.waitForAbort(.5):
   if not same() or child() or player.cancelled:return
   if not started:
    if time.monotonic()>=deadline:return
    if player.isPlayingVideo():
     if not matches(item):return
     started=True
   elif player.finished:break
   elif player.isPlayingVideo()and not matches(item):return
   elif not player.isPlayingVideo():return
  else:return
  if mon.waitForAbort(.7)or player.cancelled:return


def subtitle(player):
 playing=player.getPlayingFile()
 stream=digest(playing.strip())
 selection=p('moransubs.current_sub_token')
 if selection:
  record=obj(p('moransubs.current_subsync_delivery.'+selection))
  if record.get('applied')==1 and record.get('stream')==stream and record.get('link')==digest(p('moransubs.current_sub')):
   directory=subs/'cache'
   if directory.is_dir():
    for f in directory.glob('*.srt'):
     if not f.is_symlink() and digest(str(f))==record.get('path'):return f
 import subs60
 f=subs60.loaded(subs)
 if f:return f
 if '://' in playing or not os.path.isfile(playing):return
 media=Path(playing)
 if media.suffix.lower()not in ('.mkv','.mp4','.mov','.avi','.webm','.m4v'):return
 for ext in ('.he.srt','.heb.srt','.he.vtt'):
  sub=media.with_suffix(ext)
  if sub.is_file()and not sub.is_symlink():return sub

class Transcript(xbmcgui.WindowXMLDialog):
 def setup(self,choices,heading,footer,canseek):
  self.choices=choices;self.heading=heading;self.footer=footer;self.canseek=canseek
  self.index=0;self.selected=-1;self.base=0
 def onInit(self):
  self.setFocusId(4411);self.paint()
 def paint(self):
  if not same()or child():self.close();return
  self.base=max(0,min(self.index-2,len(self.choices)-6))
  self.setProperty('head',self.heading)
  self.setProperty('hint','אישור לחזרה לרגע הזה' if self.canseek else 'זיכרון מהפרק הקודם')
  self.setProperty('pos','%02d   /   %02d'%(self.index+1,len(self.choices)))
  for n in range(6):
   j=self.base+n;row=self.choices[j] if j<len(self.choices)else None
   self.setProperty('text'+str(n),row[2] if row else '')
   self.setProperty('tc'+str(n),stamp(row[0])if row and row[0]!=None else '')
   self.setProperty('sel'+str(n),'1'if j==self.index else '')
  self.setProperty('summary',self.choices[self.index][2])
  if self.choices[self.index][0] is None:self.setProperty('hint','אישור להמשך')
  self.setProperty('current',stamp(self.choices[self.index][0])if self.choices[self.index][0]!=None else 'ONYX')
  self.setProperty('foot',self.footer)
 def onAction(self,a):
  k,touch=media_key(self,a)
  if not k:return
  k=vertical_key(k,touch)
  if k in (9,10,92,216)or not same()or child():self.close();return
  if k==7:self.selected=self.index;self.close();return
  if k in (3,4,5,6):self.index=(self.index+{3:-1,4:1,5:-5,6:5}[k])%len(self.choices)
  elif k in (1,160):self.index=0
  elif k in (2,159):self.index=len(self.choices)-1
  else:return
  self.paint()
 def onClick(self,k):
  if getattr(self,'_drag44',None) and self._drag44.active:return
  if getattr(self,'_guard44',0)>0 and k not in (4550,4701,4499,4681):
      if __import__('time').monotonic()<self._guard44:return
  if k==4550:self.close()
  elif 4500<=k<=4505 and self.base+k-4500<len(self.choices):
   self.selected=self.base+k-4500;self.close()
def choose_line(choices,heading,footer,canseek=True):
 dialog=Transcript('OnyxReplay11.xml',tr('special://skin/'),'Default','1080i')
 dialog.setup(choices,heading,footer,canseek)
 dialog.doModal();selected=dialog.selected;del dialog
 return selected
def chapter(player):
 try:
  item=player.getVideoInfoTag()
  name,season,episode=item.getTVShowTitle(),item.getSeason(),item.getEpisode()
  if not name or season<1 or episode<1 or item.getMediaType()!='episode':return None
  legacy=digest(str(who)+'|'+name.casefold()+'|'+str(season))
  local=get('VideoPlayer.TVShowDBID')
  ident='db'+local if local.isdigit()and int(local)>0 else 'title'
  return (digest(str(who)+'|'+ident+'|'+name.strip().casefold()),season,episode,legacy)
 except Exception:return None

def notebook():
 if not allowed():return []
 f=store/'recaps.json'
 raw=load(f,120000).get('series',[])
 rows=current_records(raw)
 if rows!=raw:save(f,{'series':rows})
 return rows
def journal(key,lines=None):
 if not key or not allowed():return []
 records=notebook()
 if not lines:return recap_list(records,*key)
 # The new consent explicitly covers subsequent episodes in the same show.
 token,season,ep,legacy=key
 rec=dict(format=2,k=token,s=season,ep=ep,ts=int(time.time()),cues=[[round(a,2),round(b,2),clean(c)]for a,b,c in lines[:5]])
 if not current_records([rec]):return False
 keep=[r for r in records if not (r['ep']==ep and ((r['k']==token and r.get('s')==season)or r['k']==legacy))]
 data=[rec]+keep[:17];save(store/'recaps.json',{'series':data})
 return notebook()==data
def forget(record):
 if not allowed():return False
 old=notebook()
 remaining=[r for r in old if r!=record]
 if len(remaining)==len(old):return False
 save(store/'recaps.json',{'series':remaining})
 return notebook()==remaining
class Recap(xbmcgui.WindowXMLDialog):
 def setup(self,key,chapters):
  self.entries=chapters;self.key=key;self.pos=0;self.erase=False
 def onInit(self):
  self.setFocusId(4411);self.paint()
 def valid(self):
  video=xbmc.Player()
  return allowed()and video.isPlayingVideo() and chapter(video)==self.key
 def paint(self):
  if not self.entries or not self.valid():self.close();return
  show=self.setProperty
  self.pos=min(len(self.entries)-1,self.pos)
  (season,ep),record=self.entries[self.pos]
  show('heading','בפרקים הקודמים'if len(self.entries)>1 else 'בפרק הקודם'if season==self.key[1]and ep==self.key[2]-1 else 'תזכורת מהסדרה')
  show('episode','עונה %d    ·    פרק %d'%(season,ep))
  show('erase','1'if self.erase else '')
  show('count','%02d   /   %02d'%(self.pos+1,len(self.entries)))
  for i in range(3):
   index=self.entries[i][0]if i<len(self.entries)else None
   show('name'+str(i),'עונה %d  ·  פרק %d'%index if index else '')
   show('focus'+str(i),'1' if self.pos==i and not self.erase else '')
  for i in range(5):
   cue=record['cues'][i] if i<len(record['cues'])else None
   show('text'+str(i),clean(cue[2]) if cue else '')
   show('time'+str(i),stamp(cue[0])if cue else '')
  show('guide','אישור למחיקת התזכורת המסומנת' if self.erase else 'למעלה ולמטה למעבר בין פרקים'if len(self.entries)>1 else 'אישור לחזרה')
 def drop(self):
  if not self.valid():self.close();return
  (season,ep),record=self.entries[self.pos]
  if not xbmcgui.Dialog().yesno('מחיקת תזכורת','למחוק את המשפטים שנשמרו לעונה %d, פרק %d?'%(season,ep)):return
  if not self.valid():self.close();return
  if not forget(record):note('לא ניתן למחוק את התזכורת');return
  self.entries=journal(self.key);self.erase=False;self.paint()
 def onAction(self,a):
  k,touch=media_key(self,a)
  if not k:return
  k=vertical_key(k,touch)
  if k in (9,10,92,216) or not same()or child():self.close();return
  if k==7:
   if self.erase:self.drop()
   else:self.close()
   return
  if k==1:self.erase=True
  elif k==2:self.erase=False
  elif k in (3,4):
   self.erase=False;self.pos=(self.pos+(1 if k==4 else -1))%len(self.entries)
  else:return
  self.paint()
 def onClick(self,k):
  if getattr(self,'_drag44',None) and self._drag44.active:return
  if getattr(self,'_guard44',0)>0 and k not in (4550,4701,4499,4681):
      if __import__('time').monotonic()<self._guard44:return
  if k==4550:self.close()
  elif k==4551:self.drop()
  elif 4500<=k<4500+len(self.entries):self.pos=k-4500;self.erase=False;self.paint()
def open_recap(player,entries):
 key=chapter(player)
 if not key or not entries or not allowed():return
 entries=journal(key)
 if not entries:return
 window=Recap('OnyxRecap12.xml',tr('special://skin/'),'Default','1080i')
 window.setup(key,entries);window.doModal();del window



def rewind():
 if not allowed():return
 player=xbmc.Player()
 if not player.isPlayingVideo() or not vis('Player.SeekEnabled') or p('povil.tr.on'):return
 playing=player.getPlayingFile()
 f=subtitle(player)
 def previous_only(message):
  old=journal(chapter(player))
  if not old:note(message);return
  if vis('Window.IsActive(videoosd)'):call('Dialog.Close(videoosd,true)');xbmc.sleep(150)
  resume=not vis('Player.Paused')
  if resume:player.pause();xbmc.sleep(140)
  try:open_recap(player,old)
  finally:
   if resume and player.isPlayingVideo()and player.getPlayingFile()==playing and vis('Player.Paused')and same():player.pause()
 if not f:return previous_only('לא נמצא קובץ עברית מקומי שתואם לניגון הזה')
 when=player.getTime()
 delay=cue_shift(get('Player.SubtitleDelay'))
 if delay is None:
  return previous_only('קודי לא מסר זמן כתוביות תקין')
 lines=captions(f,when,delay)
 if not lines:return previous_only('עדיין אין משפטים בעברית שהסתיימו')
 resume=not vis('Player.Paused')
 if vis('Window.IsActive(videoosd)'):call('Dialog.Close(videoosd,true)');xbmc.sleep(150)
 if resume:player.pause();xbmc.sleep(140)
 try:
  previous=False
  while allowed()and player.isPlayingVideo() and player.getPlayingFile()==playing:
   if previous:
    # Save only the offsets of reviewed lines, never subtitle text.
    upto=digest(str(f.stat().st_mtime_ns)+'|'+str(f.stat().st_size)+'|'+str(len(lines))+'|'+str(when//120)+'|'+str(delay))
    cache=store/'highlights.json';record=load(cache,1800)
    indices=record.get('ids',[])
    if record.get('key')==upto and indices and all(isinstance(k,int)and 0<=k<len(lines) for k in indices):
     candidates=[lines[k]for k in indices]
    else:
     candidates=highlights(lines)
     save(cache,dict(key=upto,ids=[lines.index(k)for k in candidates]))
   else:candidates=list(reversed(lines[-14:]))
   key=chapter(player);old=journal(key)
   choices=list(candidates)
   def extra(label):
    choices.append((None,None,label))
    return len(choices)-1
   flip=extra('למשפטים האחרונים' if previous else 'בפעם הקודמת · משפטי מפתח עד כאן')
   back=extra('תזכורות מפרקים קודמים') if old else None
   keep=extra('שמירת תזכורת לפרקים הבאים') if key and previous else None
   idx=choose_line(choices,'בפעם הקודמת' if previous else 'מה פספסתי?','עד '+stamp(when)+'    ·    ללא המשך העלילה')
   if idx<0:return
   if idx==flip:previous=not previous;continue
   if idx==back:
    open_recap(player,old);continue
   if idx==keep:
    if xbmcgui.Dialog().yesno('שמירת תזכורת','לשמור עד חמישה משפטים בפרופיל המקומי? הם יופיעו בפרקים הבאים של הסדרה עד 30 יום. אפשר למחוק בכל עת.'):
     if chapter(player)==key and player.getPlayingFile()==playing and allowed():
      note('התזכורת נשמרה' if journal(key,candidates) else 'שמירת התזכורת נכשלה')
    continue
   if allowed() and player.isPlayingVideo() and player.getPlayingFile()==playing and subtitle(player)==f and cue_shift(get('Player.SubtitleDelay'))==delay:
    if resume and vis('Player.Paused'):
     player.pause();xbmc.sleep(180)
    player.seekTime(max(0,candidates[idx][0]-.45));xbmc.sleep(190)
   return
 finally:
  if resume and player.isPlayingVideo() and player.getPlayingFile()==playing and vis('Player.Paused')and same():player.pause()

class Credits(xbmcgui.WindowXMLDialog):
 def setup(self,title,actors,index):
  self.origin=title;self.people=actors;self.index=index
  self.i=self.j=0;self.focus='actors';self.result=None
 def onInit(self):self.paint()
 def paint(self):
  a=self.people[self.i];put=self.setProperty
  self.works=self.index.get(credit_key(a['name'],a['face']),[])
  put('origin',self.origin);put('count','%02d / %02d'%(self.i+1,len(self.people)))
  put('name',a['name']);put('part',a['role']);put('portrait',a['face'])
  title='עוד עם '+a['name']
  if self.focus=='works' and self.works:
   work=self.works[self.j];title=clean(work['title'])+('  ·  '+work['year'] if work['year'] else '')
  put('also',title)
  for key,hint in [('actors','שמאלה וימינה לדפדוף  ·  למטה לעוד אפשרויות'),('works','שמאלה וימינה לדפדוף  ·  אישור לבחירה'),('search','אישור לחיפוש לפי שם השחקן')]:
   put(key,'1' if self.focus==key else '')
   if self.focus==key:put('help',hint)
  for n in range(5):
   b=self.people[(self.i+n)%len(self.people)]if n<len(self.people)else None
   d=self.works[(self.j+n)%len(self.works)] if n<len(self.works)else None
   put('face'+str(n),b['face']if b else '');put('actor'+str(n),b['name']if b else '')
   put('initial'+str(n),b['name'][0] if b else '')
   put('work'+str(n),clean(d['title'])if d else '');put('art'+str(n),d['poster']if d else '')
 def hold(self,a):
  if not self.works or not allowed():return
  n=held_slot(self,a,4600,min(5,len(self.works)),0 if self.focus=='works' else -1)
  if n>=0:media_menu(context23(),self.works[(self.j+n)%len(self.works)],None)
 def onAction(self,a):
  k,touch=media_key(self,a)
  if not k:return
  if touch is not None and k in (1,2):
   if 195<=touch<580:self.focus='actors'
   elif touch>=660 and self.works:self.focus='works'
  if k in (9,10,92,216) or not same() or child():self.close();return
  if k in (1,2,5,6):
   step={1:1,2:-1,5:-5,6:5}[k]
   if self.focus=='actors':self.i=(self.i+step)%len(self.people);self.j=0
   elif self.focus=='works':self.j=(self.j+step)%len(self.works)
   else:self.focus='works'if self.works else 'actors'
  elif k==7 and self.focus!='actors':
   self.result=self.people[self.i]['name'] if self.focus=='search' else self.works[self.j]
   self.close();return
  elif k in (3,4,7):
   order=['actors','works','search'] if self.works else ['actors','search']
   self.focus=order[(order.index(self.focus)+(-1 if k==3 else 1))%len(order)]
  else:return
  self.paint()
 def onClick(self,k):
  if getattr(self,'_drag44',None) and self._drag44.active:return
  if getattr(self,'_guard44',0)>0 and k not in (4550,4701,4499,4681):
      if __import__('time').monotonic()<self._guard44:return
  if k==4979:
   import studio_core21
   studio_core21.search_board(self);return
  if not same() or child() or k==4550:self.close();return
  if k==4551:self.result=self.people[self.i]['name'];self.close();return
  if 4500<=k<4500+min(5,len(self.people)):
   self.i=(self.i+k-4500)%len(self.people);self.focus='actors';self.j=0;self.paint()
  elif 4600<=k<4600+min(5,len(self.works)):
   self.result=self.works[(self.j+k-4600)%len(self.works)];self.close()
def run_cast():
 if not allowed() or xbmcgui.getCurrentWindowDialogId()!=12003:return
 origin=get('ListItem.DBType'),get('ListItem.UniqueID(tmdb)')
 if origin[0]not in ('movie','tvshow'):return
 title=clean(get('ListItem.Title'));actors=[]
 for i in range(min(100,seconds(get('Container(50).NumItems')))):
  key=prefix(50,i);name=clean(get(key+'Label'))
  if not name:continue
  face=get(key+'Art(thumb)')
  if face.startswith('image://'):face=unquote(face[8:].rstrip('/'))
  actors.append(dict(name=name,role=clean(get(key+'Label2')),face=imageurl(face)))
 if not actors:return
 index=credit_index(pov/'metacache.db',origin,actors)
 if not allowed() or xbmcgui.getCurrentWindowDialogId()!=12003 or origin!=(get('ListItem.DBType'),get('ListItem.UniqueID(tmdb)')):return
 w=Credits('OnyxCredits13.xml',tr('special://skin/'),'Default','1080i')
 w.setup(title,actors,index);w.doModal();choice=w.result;del w
 if not choice or not allowed() or xbmcgui.getCurrentWindowDialogId()!=12003:return
 if isinstance(choice,dict):
  action='לנגן את ' if choice['kind']=='movie' else 'לפתוח את העונות של '
  if not xbmcgui.Dialog().yesno('עוד עם השחקנים',action+clean(choice['title'])+'?'):return
 if not allowed():return
 call('Dialog.Close(movieinformation)');xbmc.sleep(340)
 if not allowed() or xbmcgui.getCurrentWindowDialogId()==12003:return
 if isinstance(choice,str):
  call('ActivateWindow(Videos,"plugin://plugin.video.pov/?mode=person_search&query='+quote(choice,safe='')+'",return)')
 else:open_item(choice)


def main(args):
 if not same() or not args:return
 action=args[0]
 if action=='watch':watch()
 elif action=='sample43' and allowed():
  import engine43
  engine43.sample(context23())
 elif action=='board43' and allowed():
  import board43
  board43.show(context23(),{'binge':1,'wait':2}.get(args[1],0) if len(args)>1 else 0)
 elif action=='forget' and allowed():
  if not notebook():note('אין תזכורות שמורות בפרופיל הזה');return
  if xbmcgui.Dialog().yesno('מחיקת תזכורות','למחוק את כל תזכורות הפרקים בפרופיל הזה?')and allowed():
   save(store/'recaps.json',{'series':[]})
   note('התזכורות נמחקו' if not notebook()else 'המחיקה נכשלה')
 elif action=='clearpreview':forget_preview()
 elif action in ('resume','unpinall') and allowed():
  from types import SimpleNamespace
  import shelf21
  u=SimpleNamespace(**globals())
  if action=='resume':shelf21.show(u)
  else:shelf21.clear(u)
 elif action in ('jump','discover','similar') and allowed():
  from types import SimpleNamespace
  import discover21
  u=SimpleNamespace(**globals())
  if action=='jump':discover21.jump(u)
  else:discover21.discover(u,action=='similar')
 elif action=='arrivals' and allowed():
  import arrivals41
  arrivals41.show(context23())
 elif action=='plan' and allowed():
  import plan40
  plan40.show(context23())
 elif action=='pulse' and len(args)==2 and allowed():
  import weekly31
  weekly31.show(context23(),args[1],'',pulse=True)
 elif action=='weekly' and len(args) in (2,3) and allowed():
  import weekly31
  weekly31.show(context23(),args[1],args[2] if len(args)==3 else '')
 elif action=='tonight'and len(args)==2 and allowed():
  import tonight23
  tonight23.show(context23(),args[1])
 elif action in ('series','continue23')and allowed():
  import season23
  season23.perform(context23(),action=='continue23')
 elif action=='cinema51' and allowed():
  import cinema51
  cinema51.show(context23(),args[1] if len(args)>1 else 'movie')
 elif action=='cast':run_cast()
 elif action=='evening':evening()
 elif action=='align32' and allowed():
  import sync32
  sync32.open_panel(context23())
 elif action=='replay':rewind()
 elif action in ('movie','tvshow','continue'):
  run_desk(action,'continue'if action=='continue'else ('related' if 'related'in args else 'taste'))
if __name__=='__main__':
 try:main(sys.argv[1:])
 except Exception as exc:
  xbmc.log('[Onyx Studio] '+type(exc).__name__+' in '+str(sys.argv[1:2])[:22],xbmc.LOGWARNING)
  if sys.argv[1:2]!=['watch']:note('משהו לא הסתדר, נסו שוב עוד רגע')
 finally:wait62.over()
