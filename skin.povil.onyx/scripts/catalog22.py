"""On-demand catalog pages. No network or account context on import."""
import datetime,re,time,sys
from collections import OrderedDict
from pathlib import Path
import povil_place
from studio_core21 import tmdb_art,seconds

GENRES={28:'פעולה',12:'הרפתקאות',16:'אנימציה',35:'קומדיה',80:'פשע',99:'תעודה',18:'דרמה',10751:'משפחה',14:'פנטזיה',36:'היסטוריה',27:'אימה',10402:'מוזיקה',9648:'מסתורין',10749:'רומנטיקה',878:'מדע בדיוני',10770:'סרט טלוויזיה',53:'מתח',10752:'מלחמה',37:'מערבון',10759:'פעולה והרפתקאות',10762:'ילדים',10763:'חדשות',10764:'ריאליטי',10765:'מדע בדיוני ופנטזיה',10766:'אופרת סבון',10767:'אירוח',10768:'מלחמה ופוליטיקה'}
BOTH=(16,35,80,99,18,10751,9648,37)
FAMILIES={'movie':BOTH+(28,12,14,36,27,10402,10749,878,10770,53,10752),'tvshow':BOTH+(10759,10762,10763,10764,10765,10766,10767,10768)}
MOOD_IDS=((),(35,),(53,80,9648,27),(12,14,878,16,10759,10765),(18,10749),(28,10759))
ALT={'קומי':35,'רומנטי':10749,'דוקומנטרי':99,'מותחן':53,'מדע בדיוני ופנטסיה':10765,'אקשן':28,'action':28,'action & adventure':10759,'adventure':12,'animation':16,'comedy':35,'crime':80,'documentary':99,'drama':18,'family':10751,'fantasy':14,'history':36,'horror':27,'mystery':9648,'romance':10749,'science fiction':878,'sci-fi & fantasy':10765,'thriller':53,'war':10752,'western':37}
ALT['אקשן והרפתקאות']=10759
ALT.update({v:k for k,v in GENRES.items()})
def local_ids(d):
 return set(k for k in (ALT.get(s.casefold())for s in d.get('gs',[])if isinstance(s,str))if k)
def mapped(ids,family):
 result=set(ids)
 for series,movies in [(10759,(28,12)),(10765,(14,878)),(10768,(10752,))]:
  if family=='movie'and series in ids:result.update(movies)
  elif family=='tvshow'and set(movies).intersection(ids):result.add(series)
 return sorted(result.intersection(FAMILIES[family]))
def text(value,n=120):
 if not isinstance(value,str):return ''
 return ' '.join(re.sub(r'[\[\]$\x00-\x1f\u202a-\u202e\u2066-\u2069]',' ',value).split())[:n]
def he(value):return bool(re.search('[א-ת]',value or ''))
def key(d):return d['kind'],d['num']
def picture(file,size):
 if isinstance(file,str)and re.fullmatch(r'/[a-zA-Z0-9_-]{2,126}\.(?:jpg|png|webp)',file):
  return tmdb_art('https://image.tmdb.org/t/p/'+size+file)
 return ''
def today():return datetime.date.today().isoformat()
def kinds(k):return ('movie','tvshow')if k==0 else ('movie',)if k==1 else ('tvshow',)
def route(family,mode,year,page,seed=None,recommend=True):
 if family not in FAMILIES or type(mode)!=int or not 0<=mode<len(MOOD_IDS)or type(page)!=int or not 1<=page<=500:raise ValueError
 if type(year)!=int or (year and not 1870<=year<=int(today()[:4])):raise ValueError
 movie=family=='movie';slug='movie' if movie else 'tv'
 base='?language=he-IL&include_adult=false&page='+str(page)
 if seed and seed['kind']==family and not mode and not year and recommend:
  if not re.fullmatch('[1-9][0-9]{0,9}',seed['num']):raise ValueError
  return '/3/'+slug+'/'+seed['num']+'/recommendations'+base
 param='primary_release_date' if movie else 'first_air_date'
 url='/3/discover/'+slug+base+'&sort_by=popularity.desc&'+param+'.lte='+(min(today(),str(year)+'-12-31') if year else today())
 if year:url+='&'+param+'.gte='+str(year)+'-01-01'
 ids=sorted(set(MOOD_IDS[mode]).intersection(FAMILIES[family]))
 if seed:
  same=mapped(local_ids(seed),family)
  if not same:return None
  if ids and not set(ids).intersection(same):
   # Match one source genre AND one mood, using a supported conjunction.
   ids=[same[0],ids[0]]
   return url+'&with_genres='+','.join(map(str,ids))
  ids=sorted(set(ids).intersection(same))if ids else same
 if ids:url+='&with_genres='+'|'.join(map(str,ids))
 return url
def clean(raw,family,mode,year,seed,recommended):
 if not isinstance(raw,dict) or raw.get('adult',False) is not False:return
 n=raw.get('id')
 if type(n)!=int or not 0<n<10**10:return
 if seed and (family,str(n))==key(seed):return
 movie=family=='movie'
 date=raw.get('release_date' if movie else 'first_air_date')
 if not isinstance(date,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',date):return
 try:datetime.date.fromisoformat(date)
 except ValueError:return
 if date>today()or year and int(date[:4])!=year:return
 title=text(raw.get('title' if movie else 'name'))or text(raw.get('original_title'if movie else'original_name'))
 if not title:return
 ids=raw.get('genre_ids')
 ids=list(dict.fromkeys(k for k in ids[:32]if type(k)==int and k in FAMILIES[family]))if isinstance(ids,list)else []
 if mode and not set(ids).intersection(MOOD_IDS[mode]):return
 same=[GENRES[k]for k in ids if seed and k in mapped(local_ids(seed),family)]
 if seed and not recommended and not same:return
 why='  ·  '.join(same[:2])
 return dict(kind=family,num=str(n),title=title,year=date[:4],gs=[GENRES[k]for k in ids],actors=set(),plot=text(raw.get('overview'),600),poster=picture(raw.get('poster_path'),'w342'),bg=picture(raw.get('backdrop_path'),'w780'),duration=0,why=why,source='rec' if recommended else 'catalog')

def merge(items,local,seed=None):
 lookup={key(d):d for d in local}
 out=[];seen=set()
 for record in items:
  identity=key(record)
  if identity in seen:continue
  seen.add(identity)
  d=record.copy();saved=lookup.get(identity)
  if saved:
   if seed and saved.get('actors',set()) & seed.get('actors',set()):
    d['shared']=True
    d['why']='  ·  '.join(x for x in ['צוות שחקנים',d.get('why','')]if x)
   for name in ('title','plot'):
    if saved[name]and (he(saved[name])or not d[name]):d[name]=saved[name]
   for name in ('duration','bg'):
    if saved.get(name):d[name]=saved[name]
   if saved['poster']and (he(saved['title'])or not d['poster']):d['poster']=saved['poster']
  out.append(d)
 # Prefer translated titles and complete cards without dropping any English results.
 out.sort(key=lambda d:-(4*he(d['title'])+2*he(d['plot'])+bool(d['poster'])))
 return out
def arrange(items,seed=None):
 out=[]
 for pts in range(7,-1,-1):
  queues=[[],[]]
  for d in items:
   if 4*he(d['title'])+2*he(d['plot'])+bool(d['poster'])==pts:queues[int(d['kind']=='tvshow')].append(d)
  for n in range(max(map(len,queues))):
   for queue in queues:
    if n<len(queue):out.append(queue[n])
 if seed:
  # Within a language band prioritize the original medium, then a strong genre match.
  def strength(d):
   match=len(set(mapped(local_ids(seed),d['kind'])).intersection(local_ids(d)))
   return (he(d['title']),bool(d.get('shared')),d.get('source')=='rec',min(match,3),he(d['plot']),bool(d['poster']),d['kind']==seed['kind'])
  out.sort(key=strength,reverse=True)
 return out
class Catalog:
 """One per open dialog. Keep only the last 12 individual provider pages in RAM."""
 def __init__(self,get):
  self.get=get;self.cache=OrderedDict();self.limits={};self.fallback=set()
 def request(self,url,page,valid):
  if not url:return [],False
  base=url.replace('&page='+str(page),'&page=FIRST',1)
  if page>self.limits.get(base,500):return [],False
  if url in self.cache:
   self.cache.move_to_end(url)
   return self.cache[url]
  if not valid():raise InterruptedError
  data=self.get(url)
  if not valid():raise InterruptedError
  if not isinstance(data,dict)or not isinstance(data.get('results'),list)or data.get('page')!=page or type(data.get('total_pages'))!=int or data['total_pages']<0:raise ValueError
  limit=min(500,data['total_pages'])
  self.limits[base]=limit
  if len(self.limits)>32:self.limits.pop(next(iter(self.limits)))
  value=data['results'][:20],page<limit
  self.cache[url]=value
  if len(self.cache)>12:self.cache.popitem(last=False)
  return value
 def page(self,query,seed,valid):
  mode,kind,year,page=query
  out=[];more=False;failures=0;live=0
  for family in kinds(kind):
   if not valid():raise InterruptedError
   try:
    route_key=(family,mode,year)
    url=route(family,mode,year,page,seed,route_key not in self.fallback)
    if not url:continue
    rec='/recommendations?' in url
    raw,cont=self.request(url,page,valid)
    items=[clean(row,family,mode,year,seed,rec)for row in raw]
    if page==1 and rec and not cont and not any(items):
     url=route(family,mode,year,page,seed,False)
     if url:
      raw,cont=self.request(url,page,valid)
      items=[clean(row,family,mode,year,seed,False)for row in raw]
      self.fallback.add(route_key)
    more=more or cont;live+=1
    out.extend(item for item in items if item)
   except InterruptedError:raise
   except Exception:failures+=1
  return out,more,failures,live

def provider(u):
 """Resolve the installed POV client in this RunScript interpreter only.
 Kodi did not launch RunScript as plugin.video.pov, so qualify the startup
 addon lookup explicitly. Restore all import hooks even on incompatible POVs.
 No account fields, keys, request URLs or responses are stored by the skin.
 """
 if not u.allowed()or not u.vis('System.AddonIsEnabled(plugin.video.pov)'):raise RuntimeError
 ad=lambda name:Path(povil_place.under(u.tr('special://home/addons/'),name))
 paths=[ad('plugin.video.pov')/'resources/lib',ad('plugin.program.kodipovilwizard')/'resources/libs/patches']
 paths+=[ad('script.module.'+name)/'lib'for name in ('requests','urllib3','certifi','chardet','idna')]
 # Umbrella exports packages named modules and indexers too. Prefer POV's
 # explicit library in this skin RunScript, regardless of add-on load order.
 povlib=str(paths[0])
 if not paths[0].is_dir():raise RuntimeError
 if povlib in sys.path:sys.path.remove(povlib)
 sys.path.insert(0,povlib)
 for p in paths[1:]:
  if p.is_dir()and str(p)not in sys.path:sys.path.append(str(p))
 import pov_addon_window as window
 wait=window.wait_for_window
 try:
  window.wait_for_window=window.safe_addon
  from modules import kodi_utils
 finally:window.wait_for_window=wait
 original=kodi_utils.addon
 try:
  kodi_utils.addon=lambda addon_id='':original(addon_id or 'plugin.video.pov')
  from indexers import tmdb_api
 finally:kodi_utils.addon=original
 if tmdb_api.base_url!='https://api.themoviedb.org':raise RuntimeError
 def read(path):
  if not u.allowed():raise InterruptedError
  person=re.fullmatch(r'/3/person/[1-9][0-9]{0,8}/combined_credits\?language=he-IL',path)
  collection=re.fullmatch(r'/3/collection/[1-9][0-9]{0,8}\?language=he-IL',path)
  if not person and not collection and not path.startswith(('/3/discover/','/3/movie/','/3/tv/','/3/search/multi?','/3/search/tv?')):raise InterruptedError
  timeout=tmdb_api.timeout
  try:
   tmdb_api.timeout=(2.1,3.2)
   return tmdb_api.get_tmdb(path)
  finally:tmdb_api.timeout=timeout
 return read
