"""Only local pictures in the brief wait after Down. No timers outside the existing home observer."""
import time
from studio_core21 import load,digest,rows,tmdb_art
ROWS={'movies':5012,'tv':5022}
def valid(u,tab):
 return u.allowed() and u.vis('Skin.HasSetting(StudioPreview)')and not u.vis('Skin.HasSetting(POVILOrdered_'+tab+')') and not u.vis('Player.HasVideo')
def scope(u,tab):
 return digest(('preview23',u.who,tab,u.get('System.Language'),u.get('Skin.String(POVILWidget_'+tab+'_2_path)'),u.vis('Skin.HasSetting(StudioPrivacy)')))
def file(u,tab):return u.store/('shelf-'+tab+'.json')
def clear(u,tab):
 for suffix in ('','0','1','2','3','4'):u.home.clearProperty('studio.still.'+tab+suffix)
def erase(u):
 if not u.same()or u.vis('Skin.HasSetting(StudioPreview)'):return
 for tab in ROWS:
  clear(u,tab);f=file(u,tab)
  try:
   if f.is_file() and f.resolve()==u.root.resolve()/'addon_data'/u.skin/f.name:f.unlink()
  except OSError:u.note('לא ניתן היה למחוק את התצוגה השמורה')
def restore(u,tab,session):
 if not valid(u,tab)or u.p('studio.session')!=session or u.count(ROWS[tab]):return
 clear(u,tab)
 data=load(file(u,tab),1800)
 if data.get('key')!=scope(u,tab)or not isinstance(data.get('ts'),(int,float))or not 0<=time.time()-data['ts']<7200:return
 art=data.get('images')
 if not isinstance(art,list)or len(art)!=5:return
 pics=list(map(u.thumb,art))
 if not all(pics)or len(set(pics))!=5 or not valid(u,tab)or u.p('studio.session')!=session:return
 for i,pic in enumerate(pics):u.setp('studio.still.'+tab+str(i),pic)
 u.setp('studio.still.'+tab,'1')
def remember(u,tab,session):
 n=ROWS[tab];size=u.count(n)
 if size<5 or u.vis('Container(%d).IsUpdating'%n)or not valid(u,tab):return False
 urls=[]
 for i in range(size-1,size-6,-1):
  prefix=u.prefix(n,i);item=u.title(prefix)
  if not item or item['kind']!=('movie'if tab=='movies'else 'tvshow'):return False
  url=tmdb_art(item['poster'])
  if not url or url in urls:return False
  urls.append(url)
 db=max((u.root/'Database').glob('Textures*.db'),key=lambda f:int('0'+''.join(filter(str.isdigit,f.stem))),default=None)
 if not db:return False
 data=dict(rows(db,'SELECT url,cachedurl FROM texture WHERE url IN (?,?,?,?,?)',urls))
 pics=[data.get(url,'')for url in urls]
 if not all(u.thumb(path)for path in pics)or len(set(pics))!=5:return False
 if u.p('studio.session')!=session or not valid(u,tab) or u.p('povil.tab')!=tab:return False
 key=scope(u,tab);path=file(u,tab);old=load(path,1800)
 if old.get('key')==key and old.get('images')==pics and isinstance(old.get('ts'),(int,float)) and 0<=time.time()-old['ts']<900:return True
 return u.save(path,dict(images=pics,key=key,ts=int(time.time())))
class Governor:
 """Observe the existing Home loop only. Occasional missed deadlines are normal."""
 def __init__(self,light=False):
  self.light=self.busy=light
  self.slow=self.fast=self.strain=self.quiet=0
 def sample(self,value,overrun=0):
  try:fps=float(str(value).replace(',','.'))
  except (TypeError,ValueError):fps=0
  valid=1<=fps<400
  # A long suspension is not a sustained drop in rendering speed.
  late=.085<=overrun<1.5
  self.slow=self.slow+1 if (valid and fps<21) or .17<=overrun<1.5 else 0
  self.fast=self.fast+1 if valid and fps>=33 and not late else 0
  self.strain=self.strain+1 if late or (valid and fps<29) else 0
  self.quiet=self.quiet+1 if not late and (not valid or fps>=31) else 0
  if self.slow>=3:self.light=True
  if self.fast>=6:self.light=False
  if self.strain>=2 or self.light:self.busy=True
  elif self.quiet>=4:self.busy=False
  return self.light


class LookAhead:
 """One cached backdrop ahead. Keep disk and image work off the scrolling path."""
 def __init__(self):
  self.last=None
  self.direction=0
  self.warm=''
  self.settled=False
 def step(self,tab,index):
  old=self.last
  if old==(tab,index):return
  self.last=(tab,index)
  self.direction=index-old[1] if old and old[0]==tab and old[1] and index else 0
  self.settled=False
 def candidate(self,low,age):
  if low or age<.38 or self.settled or self.direction not in (1,-1):return
  self.settled=True
  tab,index=self.last
  future=index+self.direction
  if 1<=future<=10:return (5011 if tab=='movies' else 5021),10-future
 def prefetch(self,u,candidate,session):
  # A hit here means Kodi already has the file, never resolve an external URL.
  if not candidate or u.p('studio.eco') or not u.vis('Skin.HasSetting(StudioPreview)'):return
  n,j=candidate
  if u.count(n)!=10 or not u.vis('Control.HasFocus(%d)'%n):return
  label=u.prefix(n,j)
  if u.get(label+'Property(povil_rank)')!=str(10-j):return
  uri=tmdb_art(u.get(label+'Art(fanart)'))
  if not uri or uri==self.warm:return
  import sqlite3
  try:
   db=max((u.root/'Database').glob('Textures*.db'),key=lambda f:int('0'+''.join(filter(str.isdigit,f.stem))),default=None)
   conn=sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True,timeout=0)
   try:hit=conn.execute('SELECT cachedurl FROM texture WHERE url=? LIMIT 1',(uri,)).fetchone()
   finally:conn.close()
   path=u.thumb(hit[0]) if hit else None
  except (sqlite3.Error,OSError,StopIteration,ValueError):return
  if path and u.p('studio.session')==session and not u.p('studio.eco') and u.allowed() and not u.vis('Player.HasVideo') and u.vis('Control.HasFocus(%d)'%n):
   self.warm=uri
   u.setp('studio.ahead',path)
