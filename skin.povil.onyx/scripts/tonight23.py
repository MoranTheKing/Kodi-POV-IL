"""Tonight, an on-demand catalog with private, profile-scoped ranking."""
from studio_core21 import media_key
import time,math,re,random,threading
from collections import Counter
import xbmc,xbmcgui
from catalog22 import key,merge,text,he,local_ids,route,clean,GENRES,MOOD_IDS,Catalog,provider
from discover_local22 import read,MOODS
from discover21 import Discover,summary
from studio_core21 import fit33,width33,history,load,availability,finish,seconds,digest
from five_about import about

LENGTHS=(0,30,45,60,90,105,120,150,180)
SCORES=(0,6,6.5,7,7.5,8,8.5)
def score(v):
 try:
  f=float(v)
  if math.isfinite(f) and 0<f<=10:return f
 except (TypeError,ValueError,OverflowError):pass
 return 0
def param(kind,mode,minutes,minimum,page):
 url=route(kind,mode,0,page)
 if minutes not in LENGTHS or minimum not in SCORES:raise ValueError
 if minutes:url+='&with_runtime.gte=1&with_runtime.lte='+str(minutes)
 if minimum:url+='&vote_average.gte='+str(minimum)
 return url
def profile_file(u):
 path=u.store/'evening.json'
 try:
  if not path.is_symlink()and path.resolve()==u.root.resolve()/'addon_data'/u.skin/'evening.json':return path
 except (OSError,RuntimeError,ValueError):pass
def prefs(u):
 path=profile_file(u)
 if not path or not u.allowed():return {}
 obj=load(path,4096)
 values=obj.get('likes')
 if obj.get('version')!=1 or not isinstance(values,dict):return {}
 return {k:v for k,v in list(values.items())[-24:]if re.fullmatch(r'[a-f0-9]{24}',k) and isinstance(v,list)and len(v)<=5 and all(type(i)==int and i in GENRES for i in v)}
def update(u,likes):
 path=profile_file(u)
 if not u.allowed()or not path:return False
 if not likes:
  try:
   if path.exists():path.unlink()
   return True
  except OSError:return False
 return bool(u.save(path,{'version':1,'likes':dict(list(likes.items())[-24:])}))
def token(d):return digest(('evening',key(d)))
def taste(profile,likes):
 weights=Counter()
 for name,n in profile[1].items():
  for gid in local_ids({'gs':[name]}):weights[gid]+=min(4,n)
 for gs in likes.values():
  for gid in gs:weights[gid]+=5
 return weights
def rank(data,kind,mode,limit,minimum,hebrew,subcache,profile,likes,personal):
 seen,weights,resume,stars=profile
 points=taste(profile,likes)if personal else {}
 result=[];added=set()
 for i,item in enumerate(data):
  k=key(item)
  if item['kind']!=kind or k in added or k in seen or k in resume:continue
  ids=local_ids(item)
  if mode and not ids.intersection(MOOD_IDS[mode]):continue
  n=seconds(item.get('duration'))
  if limit and (n>limit*60 or (not n and not item.get('bounded'))):continue
  grade=score(item.get('rating'))
  if minimum>grade:continue
  first=int(kind=='tvshow')
  known=availability(subcache,item['num'],first,first)
  if first and known:known='פרק ראשון  ·  '+known
  elif first and hebrew!='first':
   from evidence43 import tv_label
   known=tv_label(subcache,item['num'])
  if hebrew and not known:continue
  added.add(k)
  strengths=sorted(((points.get(g,0),g)for g in ids if points.get(g,0)),reverse=True)
  marked=personal and token(item)in likes
  favored=personal and k in stars
  reason='כבר סימנתם ״עוד כאלה בשבילי״'if marked else 'מהמועדפים שלכם'if favored else 'לפי הטעם שלכם  ·  '+GENRES[strengths[0][1]]if strengths else ''
  value=9*int(favored)+sum(min(n,8)for n,_ in strengths[:2])
  # A request for more like this should surface another title first.
  if marked:value=-1
  result.append((value,2*int(he(item['title']))+int(he(item['plot'])),int(bool(item['poster'])),i,dict(item,grade=grade,known=known,reason=reason)))
 # A released, well-rated favorite with Hebrew copy makes a better first card.
 result.sort(key=lambda t:(-t[0],-t[1],-t[2],-int(t[-1]['grade']>=7),-int(bool(t[-1].get('duration'))),t[3]))
 # Rotate only near-equivalent leads. Keep the order stable within an evening.
 if len(result)>1 and not personal:
  def tier(t):return (t[:3],t[-1]['grade']>=7,bool(t[-1].get('duration')),bool(t[-1].get('bg')))
  peers=[i for i in range(min(5,len(result))) if tier(result[i])==tier(result[0])]
  chosen=peers[time.localtime().tm_yday%len(peers)]
  if chosen:result.insert(0,result.pop(chosen))
 return [r[-1] for r in result]
def minutes_label(n,series=False):
 return ('עד %d דק׳'%n+(' לפרק'if series else ''))if n else 'כמה זמן יש?'
# One menu, two distinct thresholds. The average never becomes a TMDB query.
FILTERS=((0,0),)+tuple((0,x)for x in SCORES[1:])+tuple((x,0)for x in SCORES[1:])
def grade_label(pair):
 tmdb,combined=pair
 if combined:return 'ממוצע  %.1f ומעלה'%combined
 return ('TMDB  %.1f ומעלה'%tmdb) if tmdb else 'כל הדירוגים'
def shortlist(items,limit=0,personal=False):
 # Rank only already eligible rows. No extra catalog lookup, never discard the tail.
 if not items:return []
 def review(d):
  values=d.get('rt') or {}
  count=sum(bool(values.get(site)) for site in ('tmdb','imdb','trakt','meta','tomato','popcorn','letterboxd'))
  return score(values.get('avg'))or score(d.get('grade')),count
 def value(d):
  avg,count=review(d)
  duration=seconds(d.get('duration'))
  quality=(avg-6)*.55 + min(count,4)*.19
  if count<2:quality-=.5
  fit=0
  if limit and duration:fit=1.3*min(1,duration/(limit*60))
  affinity=2.6 if personal and d.get('reason') else 0
  if d.get('reason','').startswith('כבר סימנתם'):affinity=-2
  return affinity+fit+quality+.65*bool(d.get('known'))+1.1*he(d['title'])+.6*he(d.get('plot',''))+.4*bool(d.get('poster'))
 remaining=sorted(items,key=value,reverse=True)
 lead=remaining.pop(0)
 picks=[(lead,'ההמלצה להערב')]
 if remaining:
  # A short alternative and a different genre, when the data supports either.
  runtime=seconds(lead.get('duration'))
  fast=[d for d in remaining if 0<seconds(d.get('duration'))<=runtime-12*60]
  if fast:
   quick=max(fast,key=lambda d:value(d)-seconds(d['duration'])/7200)
   picks.append((quick,'יש פחות זמן?'));remaining.remove(quick)
  known=local_ids(lead)
  other=[d for d in remaining if known and local_ids(d) and local_ids(d).isdisjoint(known)]
  if other:picks.append((other[0],'בכיוון אחר'));remaining.remove(other[0])
 out=[]
 for d,category in picks+[(v,'')for v in remaining]:
  avg,count=review(d)
  parts=[]
  if category:parts.append(category)
  if d.get('reason'):parts.append(d['reason'])
  # Hebrew availability already has a dedicated field below the synopsis.
  if count>1:parts.append('ממוצע %.1f מ־%d מקורות'%(avg,count))
  elif avg>=7:parts.append('דירוג %.1f'%avg)
  if limit and d.get('duration'):parts.append('נכנס בזמן שבחרתם')
  if d.get('reason'):parts=[d['reason']]+[s for s in parts if s!=d['reason'] and s!=category]
  out.append(dict(d,selection=category,match='   ·   '.join(parts[:2])))
 return out

class Feed:
 def __init__(self,u):
  self.u=u;self.catalog=None;self.pool=None;self.profile=None;self.subcache=None
  self.memo={};self.current=None;self.current_time=0
 def page(self,query,valid):
  u=self.u;kind,mode,limit,minimum,hebrew,personal,page=query[:7]
  combined=query[7] if len(query)==8 else 0
  if combined not in SCORES or (combined and minimum):raise ValueError
  if not valid():raise InterruptedError
  # Only the active dialog retains the last merged page and validated badges.
  # Rotating the filter within it must not reopen the DB or re-read every file.
  if time.monotonic()-self.current_time>=60:
   self.memo.clear();self.current=None;self.current_time=time.monotonic()
  source=(kind,mode,limit,minimum,page)
  failed=False
  if self.current and self.current[0]==source:
   _,merged,more=self.current
  else:
   online=[];more=False
   try:
    if self.catalog is None:self.catalog=Catalog(provider(u))
    raw,more=self.catalog.request(param(kind,mode,limit,minimum,page),page,valid)
    for entry in raw:
     d=clean(entry,kind,mode,0,None,False)
     if d:
      d.update(rating=score(entry.get('vote_average')),bounded=bool(limit))
      online.append(d)
   except InterruptedError:raise
   except Exception:failed=True
   if not valid():raise InterruptedError
   saved=read(u.pov/'metacache.db',keys=[key(d)for d in online]) if online else []
   merged=merge(online,saved)
   own={key(d):score(d.get('rating')) for d in saved}
   for d in merged:d['own']=own.get(key(d))
   if not failed:self.current=(source,merged,more)
  if self.profile is None:self.profile=history(u.pov)
  import evidence43
  if self.subcache is None or hebrew:
   self.subcache=evidence43.info(u)
  if not valid():raise InterruptedError
  results=list(merged)
  # The strict Hebrew filter may also use known candidates from the profile
  # outside the current discovery page. Never send subtitle/history data.
  if page==1 and (hebrew or failed or personal):
   if self.pool is None:self.pool=read(u.pov/'metacache.db')
   results.extend(self.pool)
  if page>1 and failed:more=False
  self.subcache=evidence43.mapped(u,results,self.subcache)
  ranked=rank(results,kind,mode,limit,minimum,hebrew,self.subcache,self.profile,prefs(u)if personal else {},personal)
  from badges23 import select
  candidates=select(u,ranked,self.memo,minimum,combined,valid)
  return shortlist(candidates,limit,personal),more,failed
class Tonight(Discover):
 fly=None
 def setup_night(self,u,kind):
  self.setup(u,None)
  self.kind=kind;self.nav='row';self.slot=0;self.limit=self.grade=0;self.hebrew=False
  self.personal=u.vis('Skin.HasSetting(StudioTaste)');self.classic=False;self.liked=prefs(u)
  self.compare=False;self.before_compare=None
  self.checking=False;self.scan=None;self.scan_note=''
  self.feed=Feed(u);self.painted={};self.attached=False;self.previous={}
 def start_request(self):
  # Begin the one requested lookup while Kodi creates the native dialog.
  # No window properties are touched until onInit. Tests can also call onInit directly.
  if self.worker is not None or not self.valid():return
  self.reload()
  self.worker=threading.Thread(target=self.pump,name='OnyxCatalog',daemon=True)
  self.worker.start()
 def onInit(self):
  self.setFocusId(4411)
  with self.lock:
   self.attached=True
   if self.worker is None:self.start_request()
   else:self.paint()
  if self.fly:self.fly.begin()
 def query(self):
  minimum,combined=FILTERS[self.grade]
  return (self.kind,self.mode,LENGTHS[self.limit],minimum,self.hebrew,self.personal,self.page,combined)
 def reload(self,delay=0,keep=False,scan=None):
  if not self.valid():return
  self.compare=False;self.before_compare=None
  self.pending=True;self.failed=False;self.more=False;self.idx=self.start=0;self.items=[]
  with self.cond:
   self.scan=scan;self.checking=False;self.scan_note=''
   self.ticket+=1;self.request=(self.ticket,self.query(),time.monotonic()+delay);self.cond.notify()
  self.paint()
 def pump(self):
  while True:
   with self.cond:
    if self.closed_flag:return
    if not self.request:
     self.cond.wait(.5)
     if self.u.mon.abortRequested():return
     continue
    ticket,q,due=self.request
    scan=self.scan
    if due>time.monotonic():self.cond.wait(max(0,due-time.monotonic()));continue
    self.request=None
   def valid():return ticket==self.ticket and self.valid()and not self.u.mon.abortRequested()and self.u.allowed()
   try:
    items,more,failed=self.feed.page(q,valid)
    items=__import__('deep62').better(items)
   except InterruptedError:continue
   except Exception:items,more,failed=[],False,True
   if not valid():continue
   with self.lock:
    if not self.valid()or self.ticket!=ticket:continue
    self.items=items;self.more=more;self.failed=failed;self.pending=False
    self.idx=next((i for i,d in enumerate(items)if key(d)==self.positions.get(q)),0)
    if not items:self.nav='top';self.slot=5 if failed else 3 if self.hebrew else 2 if self.grade else 0
    self.paint()
   if scan and not failed and valid():
    try:self.verify_page(ticket,q,valid,scan)
    except Exception as exc:xbmc.log('Onyx Hebrew check '+type(exc).__name__,xbmc.LOGWARNING)
 def verify_page(self,ticket,q,valid,targets):
  # First paint uses local data. The explicit filter checks only this page.
  import evidence43 as he
  if not valid():return
  records=targets if isinstance(targets,list) else (self.feed.current[1] if self.feed.current else [])
  if not records:return
  broad=q[4]!='first'
  links=he.id_links(self.u,records)
  tasks=[]
  for d in records:
   n=d['num'];j=int(d['kind']=='tvshow')
   known=he.tv_label(self.feed.subcache,n) if j and broad else availability(self.feed.subcache,n,j,j)
   if not known:
    tasks.append((n,links[d['kind']].get(n,''),j,j))
  if not tasks:return
  def progress(k,ok,calls,hits,end):
   if end or not valid():return
   with self.lock:
    if not valid():return
    label='בודקים  ·  %d'%calls
    self.painted['special']=label
    self.setProperty('special',label)
  with self.lock:
   if not valid():return
   self.checking=True;self.paint()
  try:
   outcome=he.verify(self.u,tasks,valid,progress,series=broad)
   if not valid():return
   self.scan_note=he.status(outcome)
   if self.scan_note and (isinstance(targets,list) and len(targets)==1 or outcome in ('busy','limit','offline')):
    self.u.note(self.scan_note)
   self.feed.subcache=None
   if not self.feed.current:return
   items,more,failed=self.feed.page(q,valid)
   with self.lock:
    if not valid() or self.compare:return
    selected=key(self.items[self.idx]) if self.items else None
    self.items=items;self.more=more;self.failed=failed
    self.idx=next((i for i,x in enumerate(items) if key(x)==selected),0)
    if not items:self.nav='top';self.slot=3
  finally:
   with self.lock:
    if valid():
     self.checking=False
     self.paint()
 def paint(self):
  if not self.attached or not self.valid():return
  def put(name,value):
   if self.painted.get(name)!=value:
    self.setProperty(name,value)
    self.painted[name]=value
  cur=self.items[self.idx]if self.items else {}
  anchor=getattr(self,'_anchor44',None)
  if anchor and self.idx!=anchor[0]:self._anchor44=anchor=None
  self.start=min(max(0,anchor[1] if anchor else self.idx-2),max(0,len(self.items)-5))
  series=self.kind=='tvshow'
  caps=[MOODS[self.mode][0]if self.mode else 'מצב הרוח',minutes_label(LENGTHS[self.limit],series),grade_label(FILTERS[self.grade]),'עברית בפרק 1' if self.hebrew=='first' else 'רק עם עברית'if self.hebrew else 'כתוביות','לפי הטעם שלי'if self.personal else 'התאמה אישית','חיפוש ועוד']
  for j,cap in enumerate(caps):
   put('cap'+str(j),cap);put('selected'+str(j),'1'if self.nav=='top'and self.slot==j else '')
   put('used'+str(j),'1'if (self.mode,self.limit,self.grade,self.hebrew,self.personal,False)[j] else '')
  if self.failed and not self.items and not self.pending:put('cap5','ניסיון נוסף')
  put('compare','1'if self.compare else '')
  put('canCompare','1' if len(self.items)>=3 and not self.compare else '')
  put('category','סדרות'if series else 'סרטים')
  put('loading','1'if self.pending else '')
  put('count','%02d   /   %02d'%(self.idx+1,len(self.items))if cur else '')
  put('page',str(self.page));put('next','1'if self.more else '');put('prev','1'if self.page>1 else '')
  put('special','בודקים עברית…' if self.checking else 'רשימה שמורה' if self.failed and cur else 'עמוד  '+str(self.page))
  bg=cur.get('bg','')
  if self.u.p('studio.eco'):bg=bg.replace('/w1280/','/w780/').replace('/original/','/w780/')
  about(put,dict(cur,bg=bg) if cur else None,[self.items[k] for k in (self.idx+1,self.idx-1,self.idx+2) if 0<=k<len(self.items)])
  title=cur.get('title')or ('בוחרים מה לראות…'if self.pending else 'אין כרגע התאמה')
  reason=cur.get('reason') or ('ההמלצה להערב' if self.idx==0 else 'עוד אפשרות')
  if not cur:reason='רגע, מחפשים'if self.pending else 'אפשר לשנות את הסינון'
  if not cur and self.checking:title='בודקים כתוביות בעברית…';reason='אפשר להמשיך לגלוש'
  if self.failed and not cur:title='אין חיבור לרשימה כרגע';reason='בעיה בחיבור'
  if cur and not cur['reason'] and self.idx==0:
   if self.mode:reason='מתחשק '+MOODS[self.mode][0]+'?' if self.mode in (1,3,4) else MOODS[self.mode][0]+'   ·   ההמלצה להערב'
   elif score(cur.get('rt',{}).get('avg'))>=7:reason='ההמלצה להערב   ·   דירוג גבוה'
  if cur and cur.get('match'):
   reason='   ·   '.join(x for x in cur['match'].split('   ·   ') if not x.startswith('ממוצע ')) or ('דירוג גבוה' if score(cur.get('rt',{}).get('avg'))>=8 else 'עוד אפשרות')
  width=width33(title)
  put('name',title);put('long','2' if width>2110 else '1' if width>1600 else '')
  put('headline',fit33(title,3220,2) if width>2110 else title)
  put('why',fit33(reason,3260));put('bg',bg)
  if self.fly and self.items:self.fly.found(self.items[0].get('bg'))
  fields=[];sub='';eta=''
  if cur:
   fields=[cur['year'],' / '.join('אקשן' if x=='פעולה' else x for x in cur['gs'][:2])]

   duration=seconds(cur.get('duration'))
   if duration:
    fields.append('%d דקות'%math.ceil(duration/60))
    eta='מתחילים עכשיו, מסיימים ב־'+finish(duration)
   elif self.limit:fields.append(minutes_label(LENGTHS[self.limit],series))
   sub=cur.get('known','')
  # No imports on the GUI thread, and no rating writes for empty loading frames.
  rt=cur.get('rt',{})
  sites=('tmdb','imdb','trakt','meta','tomato','popcorn','letterboxd')
  put('scores46','1' if any(rt.get(q) for q in sites) else '');put('avgof','מ־%d מקורות'%sum(bool(rt.get(q)) for q in sites))
  if sum(bool(rt.get(q)) for q in sites)<2:rt={k:v for k,v in rt.items() if k!='avg'}
  for name in self.previous.keys()-rt.keys():put('rt.'+name,'')
  for name,value in rt.items():put('rt.'+name,value)
  self.previous=rt
  put('meta',__import__('deep62').short('  ·  '.join(x for x in fields if x)));put('eta',eta);put('sub',sub)
  plot=summary(cur.get('plot',''))
  if not cur and not self.pending:
   plot='הבדיקה מתבצעת ברקע.' if self.checking else self.scan_note or ('אין מידע עדכני על כתוביות בעברית לפרק הראשון.' if self.hebrew=='first' and series else 'עדיין לא מצאנו. אפשר לבדוק עוד בתפריט כתוביות.' if self.hebrew else 'נסו לשנות את משך הצפייה או את הדירוג.')
   if self.grade and not self.hebrew:
    plot='אין בעמוד הזה שום דבר בדירוג שבחרתם.'
    if self.more:plot+=' לחצו למטה לעמוד הבא.'
   if self.failed:plot='בדקו את חיבור האינטרנט או נסו שוב בעוד רגע.'
  put('plot',plot)
  for n in range(5):
   i=self.start+n;d=self.items[i]if i<len(self.items)else {}
   suffix=str(n)
   put('item'+suffix,'1'if d else '');put('title'+suffix,d.get('title',''))
   if not self.compare:put('pick'+suffix,d.get('selection',''))
   if n<3:
    mins=seconds(d.get('duration'))
    ratings=d.get('rt') or {}
    avg=score(ratings.get('avg')) if sum(bool(ratings.get(q)) for q in sites)>1 else 0
    tmdb=score(d.get('grade')) or score(d.get('rating'))
    put('average'+suffix,('%.1f'%avg) if avg else '')
    put('facts'+suffix,'' if avg else ('TMDB   %.1f'%tmdb if tmdb else 'אין דירוג'))
    if self.compare:
     pick=d.get('selection') or '   ·   '.join(filter(None,[d.get('year','')]+d.get('gs',[])[:1]))
     if n==self.compare_focus:pick='הבחירה שלך'
     put('pick'+suffix,fit33(pick,1170))
    put('stop'+suffix,(('%d דק׳   ·   מסיימים ב־'%math.ceil(mins/60))+finish(mins))if mins else 'לא ידוע כמה זמן')
    put('language'+suffix,('עברית לפרק הראשון' if series and d['known'].startswith('פרק ראשון') else 'יש פרקים בעברית' if series else 'נמצאה עברית') if d.get('known') else 'אפשר לבדוק עברית')
    put('translated'+suffix,'1' if d.get('known') else '')
   name=d.get('title','')
   put('caption'+suffix,fit33(name,1350,2))
   fallback='\n'.join(filter(None,(d.get('year',''),fit33((d.get('gs') or [''])[0],690,2))))
   put('fallback'+suffix,fallback if not d.get('poster') else fit33(name,690,4))
   if n<3:
    put('versus'+suffix,fit33(name,1770,2))
    put('cover'+suffix,'\n'.join(filter(None,(d.get('year',''),*d.get('gs',[])[:2]))))
   put('wrap'+suffix,'1' if width33(name)>1130 else '')
   put('poster'+suffix,d.get('poster',''))
   put('hot'+suffix,'1'if d and self.nav=='row' and i==self.idx else '')
  put('action','לפתיחת העונות' if series else 'לניגון')
  if self.pending:hint='אפשר להמשיך לסנן בזמן הטעינה'
  elif not cur and self.failed:hint='אישור לניסיון נוסף   ·   חזרה לסגירה' if self.slot==5 else 'ימינה ושמאלה לבחירה   ·   אישור לשינוי'
  elif not cur and self.more:hint='למטה לעמוד הבא    ·    אישור לשינוי מסנן'
  elif not cur:hint='ימינה ושמאלה לבחירה   ·   אישור לשינוי מסנן'
  elif self.nav=='top':hint='ימינה ושמאלה לבחירה    ·    אישור לשינוי    ·    למטה לכרזות'
  else:hint='למעלה לסינון    ·    אישור '+('לעונות' if series else 'לניגון')+'    ·    למטה לאפשרויות'
  put('hint',hint)
 def turn(self,step):
  if self.pending or (step<0 and self.page<2)or(step>0 and not self.more):return
  if self.items:
   if len(self.positions)>20:self.positions.pop(next(iter(self.positions)))
   self.positions[self.query()]=key(self.items[self.idx])
  self.page+=step;self.nav='row';self.reload(scan=bool(self.hebrew))
 def options(self):
  ops=[('lookup','חיפוש והוספה לפי שם')]
  if self.more:ops.append(('next','לעמוד הבא'))
  if self.page>1:ops.append(('back','לעמוד הקודם'))
  if self.items:
   d=self.items[self.idx]
   ops.append(('board','הוספה לשמורים, למעקב או לשילוב'))
   ops.append(('check_he','בדיקת עברית לסדרה' if self.kind=='tvshow' else 'בדיקת עברית לסרט'))
   ops.append(('favorites','מועדפי POV'))
   if d.get('plot'):ops.append(('info','תקציר'))
   if local_ids(d):ops.append(('like','הסרה מהטעם שלי' if token(d)in self.liked else 'עוד כאלה בשבילי'))
   if len(self.items)>=3:ops.append(('compare','להשוות אותו לעוד שניים'))
   ops.append(('mix','ערבוב ההצעות'))
  if self.failed:ops.append(('retry','ניסיון נוסף'))
  ops.extend([('reset','איפוס מסננים'),('classic','להגריל שלושה')])
  if self.liked:ops.append(('clear','מחיקת סימוני הטעם שלי'))
  n=xbmcgui.Dialog().select(('אפשרויות לערב   ·   '+fit33(d['title'],1880)) if self.items else 'אפשרויות לערב',[line for k,line in ops])
  if not 0<=n<len(ops)or not self.valid()or not self.u.allowed():return
  k=ops[n][0]
  if k=='check_he':
   self.positions[self.query()]=key(d)
   self.reload(scan=[d]);return
  if k in ('lookup','board'):
   import board43
   board43.shortcut(self.u,d if k=='board' else None);return
  if k=='favorites':
   from studio_core21 import favorite_action
   favorite_action(self.u,d);return
  if k=='info':
   xbmcgui.Dialog().textviewer(d['title'],summary(d.get('plot','')));return
  if k in ('next','back'):self.turn(1 if k=='next'else -1);return
  if k=='classic':self.classic=True;self.leave();return
  if k=='compare':
   self.toggle_compare();return
  if k=='mix':
   random.shuffle(self.items);self.idx=0;self.nav='row';self.paint();return
  if k=='reset':self.mode=self.limit=self.grade=0;self.hebrew=False
  if k=='like':
   likes=dict(self.liked);ident=token(d)
   if ident in likes:del likes[ident]
   else:likes[ident]=sorted(local_ids(d))[:5]
   if not update(self.u,likes):self.u.note('השמירה נכשלה');return
   self.liked=prefs(self.u)
   if ident in self.liked:
    self.personal=True;self.u.call('Skin.SetBool(StudioTaste)')
    self.u.note('נשמר בטעם שלי בפרופיל הזה')
  if k=='clear':
   if not xbmcgui.Dialog().yesno('הטעם שלי','למחוק את הסימונים המקומיים בפרופיל הזה?'):return
   if not update(self.u,{}):self.u.note('המחיקה נכשלה');return
   self.liked={};self.personal=False;self.u.call('Skin.Reset(StudioTaste)')
  if k!='retry':self.page=1
  self.nav='row';self.reload()
 def toggle_compare(self):
  # Keep the focused title even at the end of a long page.
  if self.compare:
   self.items,self.idx=self.before_compare,self.compare_idx
   self.before_compare=None;self.compare=False
  elif len(self.items)>=3:
   start=min(self.idx,len(self.items)-3)
   self.before_compare,self.compare_idx=self.items,self.idx
   self.items=self.items[start:start+3];self.idx-=start;self.compare_focus=self.idx;self.compare=True
  else:return
  self.nav='row';self.paint()
 def change(self):
  n=self.slot
  if n==5:
   if self.failed and not self.items and not self.pending:self.nav='row';self.reload()
   else:self.options()
   return
  if n==4:
   choices=['בלי התאמה אישית','לפי הצפייה והמועדפים בפרופיל הזה']
   if self.liked:choices.append('מחיקת הסימונים שלי וכיבוי ההתאמה')
   v=xbmcgui.Dialog().select('הטעם שלי  ·  חישוב מקומי',choices,preselect=int(self.personal))
   if not self.valid()or not self.u.allowed()or v<0:return
   if v==2:
    if not xbmcgui.Dialog().yesno('הטעם שלי','למחוק את הסימונים המקומיים בפרופיל הזה?'):return
    if not update(self.u,{}):self.u.note('המחיקה נכשלה');return
    self.liked={}
   self.personal=v==1;self.u.call('Skin.SetBool(StudioTaste)'if self.personal else'Skin.Reset(StudioTaste)')
  else:
   options=([t for t,_ in MOODS],['ללא מגבלה']+[minutes_label(x,self.kind=='tvshow')for x in LENGTHS[1:]],[grade_label(x)for x in FILTERS],['לא משנה','סדרות עם פרקים בעברית' if self.kind=='tvshow' else 'סרטים עם עברית','לבדוק אם יש עברית לעוד סרטים וסדרות']+(['חובה עברית בפרק הראשון'] if self.kind=='tvshow' else []))
   labels=['מה מתחשק לראות?','כמה זמן יש לצפייה?','דירוג מינימלי  ·  ממוצע או TMDB','זמינות עברית']
   v=xbmcgui.Dialog().select(labels[n],options[n],preselect=(self.mode,self.limit,self.grade,3 if self.hebrew=='first' else int(self.hebrew))[n])
   if not 0<=v<len(options[n])or not self.valid():return
   if n==0:self.mode=v
   elif n==1:self.limit=v
   elif n==2:self.grade=v
   else:
    if v==2:
     import board43
     page_items=self.feed.current[1] if self.feed.current else []
     visible=self.items[self.idx:]+self.items[:self.idx]
     board43.show(self.u,0,'',[0],visible+list(page_items))
     if not self.valid():return
    self.hebrew='first' if v==3 else bool(v)
  if n!=3:self.page=1
  scan=None
  if n==3 and v in (1,3):
   # Match the visible order, not the provider's unsorted list.
   visible=self.items[self.idx:]+self.items[:self.idx]
   page=self.feed.current[1] if self.feed.current else []
   wanted={key(d) for d in page}
   scan=[d for d in visible if key(d) in wanted]
   shown={key(d) for d in scan}
   scan.extend(d for d in page if key(d) not in shown)
  self.nav='top';self.reload(0 if n==2 else .12,scan=scan)
 def choose(self):
  if not self.items or self.pending or not self.u.allowed():return
  d=self.items[self.idx]
  ask='לפתוח את העונות של 'if self.kind=='tvshow'else'לנגן את '
  if xbmcgui.Dialog().yesno('מה רואים הערב?',ask+'״'+d['title']+'״?')and self.valid()and self.u.allowed():
   self.result=d;self.leave()
 def hold(self,a):
  from studio_core21 import held_slot, media_menu
  with self.lock:
   if not self.valid() or self.pending:return
   if a.getId()==117 and not self.compare:
    self.options();return
   if not self.items:return
   n=held_slot(self,a,4760 if self.compare else 4600,3 if self.compare else 5,self.idx-self.start if self.nav=='row' else -1)
   if not 0<=n<len(self.items)-self.start:return
   self.idx=self.start+n;self.nav='row';self.paint()
   if self.compare:media_menu(self.u,self.items[self.idx],self.choose)
   else:self.options()
 def onAction(self,a):
  if self.fly and self.fly.skip(a.getId()):return
  k,touch=media_key(self,a)
  if k not in (1,2,3,4,5,6,7,9,10,92,216):return
  with self.lock:
   if not self.valid():self.leave();return
   if k in (9,10,92,216):
    if self.compare:
     self.toggle_compare();return
    if self.nav=='row' and self.page>1 and k!=10:self.turn(-1)
    else:self.leave()
    return
   if self.compare:
    if k in (1,2):self.idx=max(0,min(len(self.items)-1,self.idx+(1 if k==1 else -1)));self.paint()
    elif k==7:self.choose()
    return
   if k==7:
    if self.nav=='top':self.change()
    else:self.choose()
    return
   if touch is not None:
    if k==4 and self.nav=='row':return
    if k in (1,2):
     if 480<=touch<604:self.nav='top'
     elif touch>=604 and self.items:self.nav='row'
   if k==3:self.nav='top'
   elif k==4:
    if self.nav=='row':self.options();return
    if self.items or self.pending:self.nav='row'
    elif self.more:self.turn(1);return
   elif self.nav=='top':self.slot=(self.slot+(1 if k in(1,6)else -1))%6
   elif self.items:
    if self.idx==len(self.items)-1 and k==1 and self.more:self.turn(1);return
    if self.idx==0 and k==2 and self.page>1:self.turn(-1);return
    self.idx=max(0,min(len(self.items)-1,self.idx+{1:1,2:-1,5:-5,6:5}[k]))
   self.paint()
 def onClick(self,k):
  if self.fly and self.fly.skip(7):return
  if getattr(self,'_drag44',None) and self._drag44.active:return
  if getattr(self,'_guard44',0)>0 and k not in (4550,4701,4499,4681):
      if __import__('time').monotonic()<self._guard44:return
  with self.lock:
   if not self.valid()or k==4701:self.leave();return
   if self.compare:
    if k==4770:
     self.toggle_compare()
    elif 4760<=k<4760+len(self.items):
     if self.idx==k-4760:self.choose()
     else:self.idx=k-4760;self.paint()
    return
   if k==4771:self.toggle_compare();return
   if 4500<=k<4506:self.nav='top';self.slot=k-4500;self.change();return
   if k in (4703,4704):self.turn(1 if k==4703 else -1);return
   if 4600<=k<4605 and self.start+k-4600<len(self.items):
    i=self.start+k-4600
    if self.nav=='row'and self.idx==i:self.choose()
    else:self.idx=i;self.nav='row';self.paint()

def can_open(u):
 # A preview belongs to the home screen. Opening a modal tells the
 # trailer service to retire it. Never issue Stop against user playback.
 if not u.vis('Player.HasVideo'):return True
 path=u.p('povil.tr.file')
 try:return bool(path) and xbmc.Player().getPlayingFile()==path
 except Exception:return not u.vis('Player.HasVideo')

def show(u,kind):
 tab='movies'if kind=='movie'else 'tv'
 def valid():return u.allowed()and u.p('povil.tab')==tab and u.vis('Window.IsActive(home)')and can_open(u)
 if kind not in ('movie','tvshow')or not valid():return
 win=Tonight('OnyxTonight23.xml',u.tr('special://skin/'),'Default','1080i')
 win.setup_night(u,kind)
 try:
  win.fly=__import__('dive62').Search(win,kind);win.start_request();win.doModal();selected=win.result;classic=win.classic
 finally:
  win.shutdown()
  if win.fly:win.fly.end()
 del win
 if not valid():return
 if classic:u.call('RunPlugin(plugin://plugin.program.kodipovilwizard/?mode=tonight&kind='+('movie'if kind=='movie'else'tv')+')')
 elif selected:u.open_item(selected)
