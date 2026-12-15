"""Explicitly opened, local-only personal continuation view. No startup hooks or provider requests."""
import math,re
import xbmc,xbmcgui
from studio_core21 import digest,load,rows,seconds,finish,stamp
def pin_key(d):
 # A single pin follows a series between episodes, independent of any account.
 return digest(('series' if d['kind']=='episode' else 'film',d['num']))
def pin_path(u):
 f=u.store/'pinned.json'
 try:
  if f.is_symlink() or f.resolve()!=u.root.resolve()/'addon_data'/u.skin/'pinned.json':return None
  return f
 except (OSError,ValueError,RuntimeError):return None
def pins(u):
 f=pin_path(u)
 if f is None or not u.allowed():return []
 raw=load(f,1500)
 if raw.get('version')!=1 or not isinstance(raw.get('keys'),list):return []
 return list(dict.fromkeys(k for k in raw['keys'] if isinstance(k,str)and re.fullmatch('[0-9a-f]{24}',k)))[:20]
def write_pins(u,keys):
 if not u.allowed():return False
 f=pin_path(u)
 if f is None or len(keys)>20:return False
 if keys:
  if f.with_suffix('.tmp').is_symlink():return False
  if not u.save(f,dict(version=1,keys=keys)):return False
 else:
  try:
   if f.exists():
    if not u.allowed():return False
    f.unlink()
  except OSError:return False
 return u.allowed() and pins(u)==keys
def clear(u):
 if not pins(u):u.note('אין כותרים מוצמדים בפרופיל הזה');return
 if xbmcgui.Dialog().yesno('הסרת הצמדות','להסיר את כל ההצמדות בפרופיל הזה? היסטוריית הצפייה תישמר.'):
  if u.allowed():u.note('ההצמדות הוסרו' if write_pins(u,[])else 'לא ניתן להסיר את ההצמדות')
def progress(db):
 # Query only the active profile. Never save its history, names or playback locations.
 raw=rows(db,"SELECT db_type,media_id,season,episode,curr_time FROM progress WHERE db_type IN ('movie','episode','tvshow') ORDER BY last_played DESC LIMIT 150")
 result={}
 for typ,num,s,e,at in raw:
  if typ!='movie'and not seconds(e):continue
  key=('movie',str(num),0,0)if typ=='movie'else ('episode',str(num),seconds(s),seconds(e))
  result.setdefault(key,(seconds(at),len(result)))
 return result
def media(d):
 return (d['kind'],d['num'],d.get('season',0),d.get('episode',0))
def prepare(data,records):
 out=[];seen=set()
 for raw in data:
  d=dict(raw);key=media(d)
  if key in seen or d.get('future')or d['kind']not in ('movie','episode'):continue
  seen.add(key)
  pct=min(100,seconds(d.get('pct')))
  runtime=seconds(d.get('duration'))
  pos,seq=records.get(key,(0,10000))
  # Trust the current row if its progress differs materially from stale local history.
  if runtime and (pos>=runtime or (pct and abs(100*pos/runtime-pct)>2)):pos=0
  elapsed=pos or runtime*pct//100
  if not pct and runtime and elapsed:pct=min(99,round(elapsed*100/runtime))
  if pct==100:continue
  fresh=bool(d.get('nextup')and not pct and not elapsed)
  d.update(pin=pin_key(d),pct=pct,spent=elapsed,remain=max(0,runtime-elapsed),seq=seq,fresh=fresh)
  out.append(d)
 return out
def ranked(pool,keys,kind='all',limit=0):
 def order(d):
  return (keys.index(d['pin']) if d['pin']in keys else 21,d['fresh'],d['seq'])
 def good(d):
  if limit and not 0<d['remain']<=limit*60:return False
  return kind=='all' or kind=='pinned'and d['pin']in keys or kind=='ongoing'and not d['fresh'] or kind=='next'and d['fresh'] or d['kind']==kind
 return sorted([d for d in pool if good(d)],key=order)
def minutes(num):
 if not num:return ''
 return str(math.ceil(num/60))+' דקות' if num>60 else 'דקה אחת'
def title(d):return d.get('series') or d.get('title') or 'ללא שם'
def tagline(d):
 if d['kind']=='movie':return 'סרט'+('   ·   '+d['year'] if d.get('year')else '')
 return 'עונה %d   ·   פרק %d'%(d['season'],d['episode'])
class Shelf(xbmcgui.WindowXMLDialog):
 kinds=(('all','הכול'),('ongoing','באמצע צפייה'),('next','הפרק הבא'),('movie','סרטים'),('episode','פרקים'),('pinned','מוצמדים'))
 def setup(self,u,pool):
  self.u=u;self.pool=pool;self.limit=0;self.mode=0;self.pos=0;self.btn=0;self.choice=None
  self.privacy=u.vis('Skin.HasSetting(StudioPrivacy)')
  self.keys=pins(u);self.refresh()
 def valid(self):
  u=self.u
  return u.same()and not u.child()and u.vis('Skin.HasSetting(StudioPrivacy)')==self.privacy
 def refresh(self,keep=None):
  self.items=ranked(self.pool,self.keys,self.kinds[self.mode][0],self.limit)
  self.pos=next((j for j,d in enumerate(self.items)if media(d)==keep),0)
  if not self.items:self.btn=2 if not self.limit else 3
 def onInit(self):
  self.setFocusId(4411);self.paint()
 def paint(self):
  if not self.valid():self.close();return
  setv=self.setProperty;items=self.items;total=len(items)
  d=items[self.pos]if total else None
  self.base=min(max(0,self.pos-1),max(0,total-4))
  setv('counter','%02d   /   %02d'%(self.pos+1,total)if d else '')
  setv('title',title(d)if d else 'אין כותרים בסינון הזה')
  setv('poster',d['poster']if d and not d.get('bg') and d['poster']!='povil/ambient.jpg' else '')
  setv('bg',d.get('bg','') if d else '')
  setv('meta',tagline(d)if d else 'אפשר לשנות את הסינון או לבחור זמן אחר')
  setv('detail',d['title']if d and d.get('series')and d['title']!=tagline(d)and not self.privacy else '')
  setv('tag','מוצמד'if d and d['pin']in self.keys else '')
  setv('private','פרטי הפרק מוסתרים'if d and self.privacy and d['kind']=='episode'and not d.get('played')else '')
  setv('badge',('הפרק הבא' if d['fresh']else 'באמצע צפייה')if d else 'המשך צפייה')
  setv('has','1'if d else '')
  setv('status',('נותרו '+minutes(d['remain']) if d['remain']>60 else 'נותרה דקה אחת' if d['remain'] else 'משך לא ידוע')if d else '')
  setv('finish','סיום משוער   '+finish(d['remain'])if d and d['remain']else '')
  setv('elapsed',('נצפו '+str(d['pct'])+'%') if d and d['pct']else 'טרם התחלתם'if d and d['fresh']else '')
  setv('elapsedclock',stamp(d['spent']) if d and d['spent'] else '')
  setv('duration',stamp(d['duration']) if d and d['duration'] else '')
  setv('tip','למעלה ולמטה לבחירה    ·    לצדדים לפעולות'if d else 'אישור לשינוי הבחירה')
  setv('summary',self.kinds[self.mode][1]+('    ·    עד %d דקות'%self.limit if self.limit else ''))
  for j in range(4):
   n=self.base+j
   a=items[n]if n<total else None
   def put(k,v):setv(k+str(j),v if a else '')
   put('sel','1' if n==self.pos else '')
   if a:
    put('name',title(a));put('pic',a['poster']);put('pinned','1'if a['pin']in self.keys else '')
    put('info',tagline(a)+('   ·   הפרק הבא' if a['fresh']else '   ·   %d%%'%a['pct']if a['pct']else ''))
    put('rest',minutes(a['remain'])+' לסיום' if a['remain']else 'משך לא ידוע')
   else:
    for key in ('name','pic','info','rest','pinned'):put(key,'')
  names=['ניגון' if d and d['fresh']else 'המשך צפייה','הסרת הצמדה'if d and d['pin']in self.keys else 'הצמדה','סינון','זמן פנוי']
  for n,name in enumerate(names):
   setv('btn'+str(n),name if d or n>=2 else '')
   setv('on'+str(n),'1'if self.btn==n else '')
  try:
   bar=self.getControl(4420);bar.setPercent(float(d['pct']if d else 0))
  except (RuntimeError,AttributeError):pass
 def select(self):
  u=self.u
  if not self.valid()or not u.allowed():self.close();return
  cur=self.items[self.pos]if self.items else None
  if self.btn==0 and cur:self.choice=cur;self.close();return
  if self.btn==1 and cur:
   keys=list(self.keys);key=cur['pin']
   if key in keys:keys.remove(key)
   elif len(keys)>=20:u.note('אפשר להצמיד עד 20 כותרים. הסירו הצמדה כדי לפנות מקום.');return
   else:keys.insert(0,key)
   if not write_pins(u,keys):u.note('לא ניתן לשנות את ההצמדה');return
   self.keys=keys;self.btn=0;self.refresh(media(cur))
  if self.btn==2:
   labels=[name+'    ·    '+str(len(ranked(self.pool,self.keys,k,self.limit))) for k,name in self.kinds]
   at=xbmcgui.Dialog().select('המשך צפייה',labels,preselect=self.mode)
   if at<0 or at>=len(self.kinds):return
   self.mode=at;self.btn=0;self.refresh()
  elif self.btn==3:
   pool=ranked(self.pool,self.keys,self.kinds[self.mode][0])
   win=self.u.TimeBoard('OnyxDuration12.xml',u.tr('special://skin/'),'Default','1080i')
   win.setup([dict(a,title=title(a)) for a in pool],self.limit);win.doModal();choice=win.choice;del win
   if choice is None:return
   self.limit=choice;self.btn=0;self.refresh()
  self.paint()
 def onAction(self,a):
  k=a.getId()
  if k in (9,10,92,216) or not self.valid():self.close();return
  if k==7:self.select();return
  if k in (1,2):self.btn=max(0 if self.items else 2,min(3,self.btn+(1 if k==1 else -1)))
  elif k in (3,4,5,6)and self.items:
   self.pos=max(0,min(len(self.items)-1,self.pos+{3:-1,4:1,5:-4,6:4}[k]));self.btn=0
  else:return
  self.paint()
 def onClick(self,k):
  if not self.valid() or k==4701:self.close();return
  if 4500<=k<=4503 and (self.items or k>=4502):self.btn=k-4500;self.select()
  elif 4600<=k<=4603 and self.base+k-4600<len(self.items):
   self.pos=self.base+k-4600;self.btn=0;self.paint()
def show(u):
 if not u.allowed():return
 # Preserve original plugin context for episodes, including season and bookmark.
 for _ in range(28):
  if not u.same() or u.child() or u.p('povil.tab')!='continue':return
  if not u.vis('Container(5101).IsUpdating | Container(5102).IsUpdating | Container(5103).IsUpdating') and u.p('povil.deep.continue'):break
  if u.mon.waitForAbort(.075):return
 if not u.allowed()or u.p('povil.tab')!='continue':return
 pool=prepare(u.catalog('continue'),progress(u.pov/'watched.db'))
 if not pool:u.note('אין עדיין כותרים להמשך צפייה. נסו שוב אחרי שהשורות ייטענו.');return
 if not u.allowed():return
 win=Shelf('OnyxShelf20.xml',u.tr('special://skin/'),'Default','1080i')
 win.setup(u,pool);win.doModal();selection=win.choice;del win
 if selection and u.allowed():
  if u.open_item(selection)is False:u.note('הרשימה השתנתה. בחרו שוב את הפרק.')
