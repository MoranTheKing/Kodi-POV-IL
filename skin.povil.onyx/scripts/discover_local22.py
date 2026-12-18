"""Optional Kodi dialogs. Listing and ranking run only on demand, against the active POV cache."""
from studio_core21 import nav_key
import re,time
import xbmc,xbmcgui
from studio_core21 import rows,obj,tmdb_art,seconds,genres,stamp,finish,credit_key
MOODS=(('הכול',()),('לצחוק',('קומדיה','comedy')),('על הקצה',('מתח','מותחן','פשע','מסתורין','אימה','thriller','crime','mystery','horror')),('לברוח קצת',('הרפתקאות','פנטזיה','מדע בדיוני','אנימציה','fantasy','adventure','science fiction','animation')),('להתרגש',('דרמה','רומנטי','רומנטיקה','drama','romance')),('אקשן',('אקשן','פעולה','action')))
KINDS=(('הכול',''),('סרטים','movie'),('סדרות','tvshow'))
def text(v,n=120):
 if not isinstance(v,str):return ''
 return ' '.join(re.sub(r'[\[\]$\x00-\x1f]',' ',v).split())[:n]
def key(d):return d['kind'],d['num']
def names(value):
 if isinstance(value,list):value=','.join(t for t in value if isinstance(t,str))
 if not isinstance(value,str):return []
 return list(dict.fromkeys(text(a,40)for a in genres(value)if text(a,40)))[:6]
def read(db,origin=None,keys=None):
 today=time.strftime('%Y-%m-%d')
 # Bound records and per-row size. Never read viewing history or persist results.
 sql="SELECT db_type,tmdb_id,meta FROM metadata WHERE db_type IN ('movie','tvshow') AND length(meta)<160000 ORDER BY rowid DESC LIMIT 170"
 if keys is None:records=rows(db,sql)
 elif not keys:return []
 else:
  wanted=list(dict.fromkeys(keys))[:40]
  clauses=' OR '.join('(db_type=? AND tmdb_id=?)'for _ in wanted)
  query='SELECT db_type,tmdb_id,meta FROM metadata WHERE ('+clauses+') AND length(meta)<160000 ORDER BY rowid DESC LIMIT 80'
  records=rows(db,query,[value for pair in wanted for value in pair])
 if origin:
  records=rows(db,"SELECT db_type,tmdb_id,meta FROM metadata WHERE db_type=? AND tmdb_id=? AND length(meta)<160000 ORDER BY rowid DESC LIMIT 1",origin)+records
 seen=set();out=[]
 for kind,num,raw in records:
  num=str(num)
  if (kind,num)in seen or not re.fullmatch('[1-9][0-9]{0,9}',num):continue
  m=obj(raw);year=seconds(m.get('year'));poster=tmdb_art(m.get('poster'))
  if str(m.get('tmdb_id',num))!=num or m.get('adult')or not poster or not text(m.get('title')):continue
  if year>int(today[:4]) or str(m.get('premiered')or '')[:10]>today:continue
  gs=names(m.get('genre'));actors=set();cast=m.get('cast')
  if isinstance(cast,list):
   for v in cast[:10]:
    if not isinstance(v,dict):continue
    k=credit_key(v.get('name'),v.get('thumbnail'))
    if k:actors.add(k)
  seen.add((kind,num))
  out.append(dict(kind=kind,num=num,title=text(m.get('title')),year=str(year or ''),gs=gs,actors=actors,
    poster=poster,rating=m.get('rating'),bg=tmdb_art(m.get('fanart')),plot=text(m.get('plot'),600),duration=seconds(m.get('duration')) if kind=='movie'else 0))
 return out
def select(pool,origin=None,mood=0,kind=0):
 ranked=[];genres0=set(origin['gs']) if origin else set()
 for d in pool:
  if kind and d['kind']!=KINDS[kind][1]:continue
  if origin and key(d)==key(origin):continue
  if mood and not any(t in g.casefold()for t in MOODS[mood][1]for g in d['gs']):continue
  score=0;reason=''
  if origin:
   common=[s for s in d['gs']if s in genres0]
   shared=len(origin['actors'] & d['actors'])
   if not common and not shared:continue
   score=len(common)*4+min(2,shared)*5+int(d['kind']==origin['kind'])
   reason='  ·  '.join((['צוות שחקנים']if shared else [])+common[:2])
  # Prefer a Hebrew title and synopsis within each relevance group.
  locale=int(bool(re.search('[א-ת]',d['title']))) * 2+int(bool(re.search('[א-ת]',d['plot'])))
  ranked.append((score*4+locale,dict(d,why=reason)))
 # Preserve provider recency on ties.
 ranked.sort(key=lambda pair:-pair[0])
 if not kind and not origin:
  # A cold visit to one hub must not crowd the other format out of the list.
  mixed=[]
  for weight in (3,2,1,0):
   movies=[d for s,d in ranked if s==weight and d['kind']=='movie']
   series=[d for s,d in ranked if s==weight and d['kind']=='tvshow']
   for n in range(max(len(movies),len(series))):
    if n<len(movies):mixed.append(movies[n])
    if n<len(series):mixed.append(series[n])
  return mixed[:40]
 return [d for _,d in ranked][:40]
STEPS=(5,10,30,60,300)
class Jump(xbmcgui.WindowXMLDialog):
 def setup(self,u,player,path,total):
  self.u=u;self.player=player;self.path=path;self.total=int(total)
  self.origin=min(self.total-1,int(player.getTime()));self.target=self.origin;self.step=1;self.choice=None
 def valid(self):
  try:
   return self.u.same() and not self.u.child() and self.player.isPlayingVideo() and self.player.getPlayingFile()==self.path and self.u.vis('Player.SeekEnabled') and not self.u.vis('VideoPlayer.Content(LiveTV)') and not self.u.p('povil.tr.on')
  except (RuntimeError,ValueError):return False
 def onInit(self):self.setFocusId(4411);self.paint()
 def paint(self):
  if not self.valid():self.close();return
  s=self.setProperty;delta=self.target-self.origin
  s('now',stamp(self.origin));s('target',stamp(self.target));s('total',stamp(self.total))
  s('left','נותרו   '+stamp(self.total-self.target))
  s('delta',('קדימה   'if delta>0 else 'אחורה   ')+stamp(abs(delta))if delta else 'מיקום נוכחי')
  s('end','סיום משוער   '+finish(self.total-self.target))
  for j in range(len(STEPS)):s('step'+str(j),'1'if j==self.step else '')
  try:self.getControl(4420).setPercent(100.*self.target/self.total)
  except (AttributeError,RuntimeError):pass
 def onAction(self,a):
  k,touch=nav_key(self,a)
  if not k:return
  if touch is not None and k in (1,2):k=3-k
  if k in (9,10,92,216)or not self.valid():self.close();return
  if k==7:self.choice=self.target;self.close();return
  if k in (3,4):self.step=max(0,min(len(STEPS)-1,self.step+(1 if k==3 else -1)))
  elif k in (1,2,5,6):self.target=min(self.total-1,max(0,self.target+{1:-1,2:1,5:-5,6:5}[k]*STEPS[self.step]))
  else:return
  self.paint()
 def onClick(self,k):
  if getattr(self,'_drag44',None) and self._drag44.active:return
  if getattr(self,'_guard44',0)>0 and k not in (4550,4701,4499,4681):
      if __import__('time').monotonic()<self._guard44:return
  if not self.valid()or k==4701:self.close();return
  if 4500<=k<=4504:self.step=k-4500;self.paint()
  elif k in (4601,4602,4607):
   self.onAction(type('Tap',(),{'getId':lambda a:k-4600})())
def jump(u):
 if not u.allowed()or u.p('povil.tr.on')or u.vis('VideoPlayer.Content(LiveTV)')or not u.vis('Player.SeekEnabled'):return
 player=xbmc.Player()
 if not player.isPlayingVideo():return
 path=player.getPlayingFile();total=player.getTotalTime()
 if total<2 or total>359999 or not path:return
 wasplaying=not u.vis('Player.Paused')
 if wasplaying and not u.vis('Player.PauseEnabled'):return
 def intact():
  return u.same()and not u.child()and player.isPlayingVideo()and player.getPlayingFile()==path and abs(player.getTotalTime()-total)<1
 if u.vis('Window.IsActive(videoosd)'):u.call('Dialog.Close(videoosd,true)');xbmc.sleep(130)
 if not intact()or not u.allowed():return
 paused=False
 try:
  if wasplaying and not u.vis('Player.Paused'):
   player.pause()
   for _ in range(15):
    if not intact():return
    if u.vis('Player.Paused'):paused=True;break
    xbmc.sleep(30)
   if not paused:return
  if not intact()or not u.allowed():return
  w=Jump('OnyxJump21.xml',u.tr('special://skin/'),'Default','1080i')
  w.setup(u,player,path,total);w.doModal()
  if w.choice is not None and w.choice!=w.origin and intact() and w.valid() and u.allowed() and u.vis('Player.Paused'):
   player.seekTime(float(w.choice));xbmc.sleep(140)
 finally:
  if paused and intact()and u.vis('Player.Paused'):player.pause()
