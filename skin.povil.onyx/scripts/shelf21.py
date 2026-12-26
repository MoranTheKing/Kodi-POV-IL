"""Explicitly opened, local-only personal continuation view. No startup hooks or provider requests."""
from studio_core21 import media_key, vertical_key
import math,re,datetime,json
import out5
import xbmc,xbmcgui
from studio_core21 import fit33,width33,digest,load,rows,seconds,finish,stamp
from five_about import about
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
 if not pins(u):u.note('עוד לא הצמדתם כלום');return
 if xbmcgui.Dialog().yesno('הסרת הצמדות','להסיר את כל ההצמדות בפרופיל הזה? היסטוריית הצפייה תישמר.'):
  if u.allowed():u.note('ההצמדות הוסרו' if write_pins(u,[])else 'לא ניתן להסיר את ההצמדות')
def hidden(u):
 if not u.allowed():return []
 obj=load(u.store/'hidden32.json',5000)
 keys=obj.get('keys') if obj.get('version')==1 else []
 return [k for k in keys if isinstance(k,str) and re.fullmatch('[a-f0-9]{24}',k)][:100] if isinstance(keys,list) else []

def conceal(u,keys):
 f=u.store/'hidden32.json'
 if not u.allowed() or f.is_symlink() or f.with_suffix('.tmp').is_symlink() or len(keys)>100:return False
 return bool(u.save(f,{'version':1,'keys':keys}) and hidden(u)==keys)

def calendar(info,seen,today):
 """Days, not hours, and those of POV's own list of episodes (out5.py). The provider does not supply an exact local broadcast time."""
 def date(value):
  return out5.held(info,value)
 def when(day):
  n=(day-today).days
  return 'היום' if n==0 else 'מחר' if n==1 else 'בעוד יומיים' if n==2 else 'בעוד %d ימים'%n if 2<n<=14 else 'ב־'+day.strftime('%d.%m.%y')
 extra=info.get('extra_info') or {}
 if not isinstance(extra,dict):return {}
 seasons=info.get('season_data') or []
 if not isinstance(seasons,list):return {}
 count=seconds(info.get('total_aired_eps'))
 prior=max([s for s,e in seen]+[0])
 result={}
 if count and 0<len(seen)<=count:
  result['advance']=('נצפה פרק אחד מתוך %d'%count if len(seen)==1 else 'נצפו %d מתוך %d פרקים ששודרו'%(len(seen),count))
 events=[]
 for key in ('next_episode_to_air','last_episode_to_air'):
  item=extra.get(key)
  if not isinstance(item,dict):continue
  s,e=seconds(item.get('season_number')),seconds(item.get('episode_number'))
  day=date(item.get('air_date'))
  if not s or not e or not day or (s,e)in seen:continue
  offset=(day-today).days
  label='עונה %d'%s if e==1 and s>1 else 'פרק חדש'
  if 0<=offset<=365 and (key=='next_episode_to_air' or offset):          # (it has been on in America: here it is tomorrow's)
   events.append((day,label+' '+when(day)))
   result['calendar']='עונה %d   ·   פרק %d   ·   '%(s,e)+day.strftime('%d.%m.%y')
  if -6<=offset<=0 and key=='last_episode_to_air':
   result['recent']='עלה פרק חדש   ·   '+('היום' if not offset else day.strftime('%d.%m'))
 for season in seasons[:160]:
  if not isinstance(season,dict):continue
  day=date(season.get('air_date'));s=seconds(season.get('season_number'))
  if not day or s<=1 or s<=prior or not seen:continue
  if 0<=(today-day).days<31:result['recent']='עונה %d עלתה החודש'%s
  elif 0<(day-today).days<=180:events.append((day,'עונה %d '%s+when(day)))
 if events:result['next']=min(events)[1]
 return result

def schedules(base,ids):
 ids=list(dict.fromkeys(str(v) for v in ids if re.fullmatch('[1-9][0-9]{0,8}',str(v))))[:40]
 if not ids:return {}
 placeholders=','.join('?' for v in ids)
 seen={};output={}
 for db in ('watched.db','traktcache.db','mdblcache.db'):
  query="SELECT media_id,season,episode FROM watched_status WHERE db_type IN ('episode','tvshow') AND season>0 AND episode>0 AND media_id IN ("+placeholders+") LIMIT 16000"
  for ident,s,e in rows(base/db,query,ids):
   if seconds(s) and seconds(e):seen.setdefault(str(ident),set()).add((seconds(s),seconds(e)))
 query="SELECT tmdb_id,meta FROM metadata WHERE db_type='tvshow' AND length(meta)<490000 AND tmdb_id IN ("+placeholders+")"
 today=datetime.date.today()
 for num,raw in rows(base/'metacache.db',query,ids):
  try:info=json.loads(raw)
  except (TypeError,ValueError,RecursionError,UnicodeError):continue
  if not isinstance(info,dict)or str(info.get('tmdb_id'))!=str(num)or info.get('adult'):continue
  from studio_core21 import tmdb_art
  output[str(num)]=dict(calendar(info,seen.get(str(num),set()),today),art=tmdb_art(info.get('poster')))
 return output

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
 kinds=(('all','הכול'),('ongoing','באמצע צפייה'),('next','הפרק הבא'),('movie','סרטים'),('episode','פרקים'),('pinned','מוצמדים'),('hidden','מוסתרים'))
 def setup(self,u,pool):
  self.u=u;self.pool=pool;self.limit=0;self.mode=0;self.pos=0;self.btn=0;self.choice=None
  self.privacy=u.vis('Skin.HasSetting(StudioPrivacy)')
  self.keys=pins(u);self.hidden=hidden(u)
  self.dates={} if self.privacy else schedules(u.pov,[d['num'] for d in pool if d['kind']=='episode'])
  self.refresh()
 def valid(self):
  u=self.u
  return u.same()and not u.child()and u.vis('Skin.HasSetting(StudioPrivacy)')==self.privacy
 def filtered(self,kind,limit):
  visible=[d for d in self.pool if (d['pin']in self.hidden)==(kind=='hidden')]
  return ranked(visible,self.keys,'all' if kind=='hidden' else kind,limit)
 def toggle(self):
  if not self.items or not self.valid() or not self.u.allowed():return
  cur=self.items[self.pos];key=cur['pin'];old=self.pos
  keys=[k for k in self.hidden if k!=key] if key in self.hidden else [key]+self.hidden
  if len(keys)>100:self.u.note('אפשר להסתיר עד 100');return
  if not conceal(self.u,keys):self.u.note('השינוי לא נשמר');return
  self.hidden=keys
  self.btn=0;self.refresh()
  if not self.items and self.mode==len(self.kinds)-1:self.mode=0;self.refresh()
  if self.items:self.btn=0;self.pos=min(old,len(self.items)-1)
  self.paint()
 def refresh(self,keep=None):
  self.items=self.filtered(self.kinds[self.mode][0],self.limit)
  self.pos=next((j for j,d in enumerate(self.items)if media(d)==keep),0)
  if not self.items:self.btn=2 if not self.limit else 3
 def onInit(self):
  self.setFocusId(4411);self.paint()
 def paint(self):
  if not self.valid():self.close();return
  setv=self.setProperty;items=self.items;total=len(items)
  d=items[self.pos]if total else None
  self.base=min(max(0,self.pos-1),max(0,total-4))
  status=self.dates.get(d['num'],{}) if not self.privacy and d and d['kind']=='episode' and d['pin']not in self.hidden else {}
  setv('next',status.get('next')or status.get('recent',''))
  setv('advance',status.get('advance',''))
  setv('recent',status.get('recent','') if status.get('next')else '')
  setv('calendar',status.get('calendar','')if not self.privacy else '')
  setv('hide',('החזרה לרשימה' if d['pin'] in self.hidden else 'הסתרה מכאן') if d else '')
  setv('counter','%02d   /   %02d'%(self.pos+1,total)if d else '')
  name=title(d)if d else 'אין כלום בסינון הזה' if self.pool else 'כאן יופיע מה שהתחלתם לראות'
  compact=d and d['poster'] and not d.get('bg') and d['poster']!='povil/ambient.jpg'
  long=width33(name)>(995 if compact else 1480)
  setv('title',name);setv('wide','1' if long else '')
  setv('headline',fit33(name,1950 if compact else 2930,2) if long else name)
  setv('poster',d['poster']if d and not d.get('bg') and d['poster']!='povil/ambient.jpg' else '')
  setv('bg',d.get('bg','') if d else '')
  about(setv,dict(d,title=name) if d else None,[dict(items[k],title=title(items[k])) for k in (self.pos+1,self.pos-1) if 0<=k<total])
  setv('meta',tagline(d)if d else 'אפשר לשנות את הסינון או לבחור זמן אחר' if self.pool else 'השתמשו בחיפוש כדי למצוא סרט או סדרה')
  detail=''
  if d and d.get('series')and not self.privacy:
   detail=re.sub(r'^\s*\d{1,2}[-./]\d{1,2}[-./]\d{4}\s*[-:·]*\s*','',d['title'])
   if detail.startswith(d['series']):detail=detail[len(d['series']):].lstrip(' ·-–:')
   detail=re.sub(r'^\s*\d{1,3}x\d{1,4}\s*[-:·]*\s*','',detail,flags=re.I)
   if detail==tagline(d):detail=''
  setv('detail',fit33(detail,2640))
  setv('tag','מוצמד'if d and d['pin']in self.keys else '')
  setv('private','פרטי הפרק מוסתרים'if d and self.privacy and d['kind']=='episode'and not d.get('played')else '')
  setv('badge',('הפרק הבא' if d['fresh']else 'באמצע צפייה')if d else 'המשך צפייה')
  setv('has','1'if d else '')
  setv('status',('נותרו '+minutes(d['remain']) if d['remain']>60 else 'נותרה דקה אחת' if d['remain'] else 'משך לא ידוע')if d else '')
  setv('finish','מסיימים ב־'+finish(d['remain'])if d and d['remain']else '')
  setv('elapsed',('נצפו '+str(d['pct'])+'%') if d and d['pct']else 'טרם התחלתם'if d and d['fresh']else '')
  setv('elapsedclock',stamp(d['spent']) if d and d['spent'] else '')
  setv('duration',stamp(d['duration']) if d and d['duration'] else '')
  tip='למעלה ולמטה לבחירה   ·   לחיצה ארוכה להסתרה'
  if self.mode==len(self.kinds)-1:tip='לחיצה ארוכה להחזרה לרשימה'
  setv('tip',tip if d else 'כדי להחזיר: סינון, ואז מוסתרים' if self.pool else 'אפשר גם לפתוח את לוח הסדרות')
  setv('summary',self.kinds[self.mode][1]+('    ·    עד %d דקות'%self.limit if self.limit else ''))
  for j in range(4):
   n=self.base+j
   a=items[n]if n<total else None
   def put(k,v):setv(k+str(j),v if a else '')
   put('sel','1' if n==self.pos else '')
   if a:
    put('name',fit33(title(a),1400));put('pic',(self.dates.get(a['num'],{}).get('art') if a['kind']=='episode' else '') or a['poster']);put('pinned','1'if a['pin']in self.keys else '')
    put('info',tagline(a)+('   ·   הפרק הבא' if a['fresh']else '   ·   %d%%'%a['pct']if a['pct']else ''))
    put('rest',minutes(a['remain'])+' לסיום' if a['remain']else 'משך לא ידוע')
   else:
    for key in ('name','pic','info','rest','pinned'):put(key,'')
  names=['ניגון' if d and d['fresh']else 'המשך צפייה','הסרת הצמדה'if d and d['pin']in self.keys else 'הצמדה','סינון','זמן פנוי','השבוע שלי']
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
  if self.btn==4:
   import plan40
   self.choice=plan40.show(u,nested=True)
   if self.choice or not self.valid():self.close()
   else:self.paint()
   return
  if self.btn==0 and cur:self.choice=cur;self.close();return
  if self.btn==1 and cur:
   keys=list(self.keys);key=cur['pin']
   if key in keys:keys.remove(key)
   elif len(keys)>=20:u.note('אפשר להצמיד עד 20. הסירו הצמדה אחת כדי לפנות מקום.');return
   else:keys.insert(0,key)
   if not write_pins(u,keys):u.note('לא ניתן לשנות את ההצמדה');return
   self.keys=keys;self.btn=0;self.refresh(media(cur))
  if self.btn==2:
   labels=[name+'    ·    '+str(len(self.filtered(k,self.limit))) for k,name in self.kinds]
   at=xbmcgui.Dialog().select('המשך צפייה',labels,preselect=self.mode)
   if at<0 or at>=len(self.kinds):return
   self.mode=at;self.btn=0;self.refresh()
  elif self.btn==3:
   pool=self.filtered(self.kinds[self.mode][0],0)
   win=self.u.TimeBoard('OnyxDuration12.xml',u.tr('special://skin/'),'Default','1080i')
   win.setup([dict(a,title=title(a)) for a in pool],self.limit);win.doModal();choice=win.choice;del win
   if choice is None:return
   self.limit=choice;self.btn=0;self.refresh()
  self.paint()
 def hold(self,a):
  from studio_core21 import held_slot, media_menu
  if not self.valid() or not self.items:return
  n=held_slot(self,a,4600,4,self.pos-self.base if not self.btn else -1)
  if not 0<=n<len(self.items)-self.base:return
  self.pos=self.base+n;self.btn=0;self.paint()
  item=self.items[self.pos]
  media_menu(self.u,item,self.select,('החזרה לרשימה' if item['pin'] in self.hidden else 'הסתרה מכאן',self.toggle))
 def onAction(self,a):
  k,touch=media_key(self,a)
  if not k:return
  if touch is not None and 200<=touch<=850:k=vertical_key(k,touch)
  if k in (9,10,92,216) or not self.valid():self.close();return
  if k==7:self.select();return
  if k in (1,2):self.btn=max(0 if self.items else 2,min(4,self.btn+(1 if k==1 else -1)))
  elif k in (3,4,5,6)and self.items:
   self.pos=max(0,min(len(self.items)-1,self.pos+{3:-1,4:1,5:-4,6:4}[k]));self.btn=0
  else:return
  self.paint()
 def onClick(self,k):
  if getattr(self,'_drag44',None) and self._drag44.active:return
  if getattr(self,'_guard44',0)>0 and k not in (4550,4701,4499,4681):
      if __import__('time').monotonic()<self._guard44:return
  if k==4979:
   import studio_core21
   studio_core21.search_board(self);return
  if not self.valid() or k==4701:self.close();return
  if k==4710:self.toggle();return
  if 4500<=k<=4504 and (self.items or k>=4502):self.btn=k-4500;self.select()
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
 if not u.allowed():return
 win=Shelf('OnyxShelf20.xml',u.tr('special://skin/'),'Default','1080i')
 win.setup(u,pool);win.doModal();selection=win.choice;del win
 if selection and u.allowed():
  if u.open_item(selection)is False:u.note('הרשימה השתנתה. בחרו שוב את הפרק.')
