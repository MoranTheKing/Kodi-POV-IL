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
 db=next((u.root/'Database').glob('Textures*.db'),None)
 if not db:return False
 data=dict(rows(db,'SELECT url,cachedurl FROM texture WHERE url IN (?,?,?,?,?)',urls))
 pics=[data.get(url,'')for url in urls]
 if not all(u.thumb(path)for path in pics)or len(set(pics))!=5:return False
 if u.p('studio.session')!=session or not valid(u,tab) or u.p('povil.tab')!=tab:return False
 key=scope(u,tab);path=file(u,tab);old=load(path,1800)
 if old.get('key')==key and old.get('images')==pics and isinstance(old.get('ts'),(int,float)) and 0<=time.time()-old['ts']<900:return True
 return u.save(path,dict(images=pics,key=key,ts=int(time.time())))
class Governor:
 def __init__(self,light=False):
  self.light=light;self.slow=self.fast=0
 def sample(self,value):
  try:fps=float(str(value).replace(',','.'))
  except (TypeError,ValueError):fps=0
  self.slow=self.slow+1 if 1<=fps<21 else 0
  self.fast=self.fast+1 if 33<=fps<400 else 0
  if self.slow>=3:self.light=True
  if self.fast>=6:self.light=False
  return self.light
