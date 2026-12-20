"""Offline studio logic. No Kodi import, no API credentials, no write access to POV."""
import os, re, json, time, math, hashlib
from pathlib import Path
from collections import Counter

def digest(text):
 return hashlib.sha256(str(text or '').encode('utf8','replace')).hexdigest()[:24]

def rows(db,sql,args=()):
 import sqlite3
 try:
  p=Path(db)
  if not p.is_file():return []
  conn=sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True,timeout=.06)
  try:return conn.execute(sql,args).fetchall()
  finally:conn.close()
 except (sqlite3.Error,OSError,ValueError):return []
 except Exception as exc:
  # Kodi runs multiple Python interpreters. After another add-on loads
  # SQLite, its exception classes may differ from this module's sqlite3.Error.
  if type(exc).__name__ in ('OperationalError','DatabaseError','InterfaceError'):return []
  raise

def obj(txt):
 try:
  value=json.loads(txt)
  return value if isinstance(value,dict)else {}
 except (ValueError,TypeError,RecursionError):return {}

def load(path,limit=3000000):
 try:
  if os.path.getsize(path)>limit:return {}
  with open(path,'rb')as f:return obj(f.read(limit))
 except OSError:return {}

def genres(v):
 if isinstance(v,list):v=','.join(str(z)for z in v)
 return [s.strip()for s in re.split(r'[,/|]',str(v or ''))if s.strip()][:5]

def seconds(t):
 try:return max(0,min(int(float(t)),360000))
 except (ValueError,TypeError,OverflowError):return 0

def stamp(sec):
 sec=seconds(sec);hr,sec=divmod(sec,3600);mins,sec=divmod(sec,60)
 return ('%d:'%hr if hr else '')+'%02d:%02d'%(mins,sec)

def availability(cache,num,season=0,episode=0,now=None):
 # A known translation candidate is not a guarantee of a matching release.
 key='%s:episode:%s:%s:he'%(num,season,episode)if episode else '%s:movie:0:0:he'%num
 entry=cache.get(key)
 if not isinstance(entry,dict):return ''
 try:
  age=(time.time()if now is None else now)-float(entry.get('ts',0))
  ttl=float(entry.get('ttl')or 0)
  if ttl<=0:ttl=604800 if entry.get('names')else 86400
  if not 0<=age<=min(ttl,604800):return ''
 except (ValueError,TypeError,OverflowError):return ''
 if isinstance(entry.get('names'),list)and any(isinstance(v,str)and v.strip()for v in entry['names']):return 'נמצאו כתוביות בעברית'
 if isinstance(entry.get('sync_rel'),list) and any(isinstance(v,str)and v.strip()for v in entry['sync_rel']):return 'נמצאה גרסה עם סנכרון מאומת'
 embedded=entry.get('embedded')
 if embedded is True or (isinstance(embedded,list) and any(isinstance(v,str)and v.strip()for v in embedded)):return 'דווח על עברית מובנית'
 return ''

def history(base):
 # Always profile-local. Keep at most one vote per title so a binge does not dominate.
 seen=set();favorite=set();resume={};weights=Counter();p=Path(base)
 for db in ('watched.db','traktcache.db','mdblcache.db'):
  for kind,num in rows(p/db,'SELECT db_type,media_id FROM watched_status ORDER BY last_played DESC LIMIT 120'):
   if str(num).isdigit():seen.add(('movie' if kind=='movie'else'tvshow',str(num)))
 for kind,num in rows(p/'watched.db','SELECT db_type,tmdb_id FROM favorites LIMIT 120'):
  favorite.add(('movie'if kind=='movie'else'tvshow',str(num)))
 for kind,num,sec in rows(p/'watched.db','SELECT db_type,media_id,curr_time FROM progress ORDER BY last_played DESC LIMIT 100'):
  if seconds(sec):resume.setdefault(('movie'if kind=='movie'else'tvshow',str(num)),seconds(sec))
 keys=seen|favorite|set(resume)
 if keys:
  ids=sorted(set(v for k,v in keys))
  for k,n,raw in rows(p/'metacache.db','SELECT db_type,tmdb_id,meta FROM metadata WHERE tmdb_id IN ('+','.join('?'for _ in ids)+')',ids):
   pair=(k,str(n))
   if pair not in keys:continue
   for g in genres(obj(raw).get('genre')):weights[g]+=2 if pair in favorite else 1
 return seen,weights,resume,favorite

def picks(items,profile,limit=0,mode='taste',seed=None):
 seen,weights,resume,stars=profile
 if seed:weights=Counter(seed.get('genres',[]))
 ranked=[];used=set()
 for pos,orig in enumerate(items):
  d=dict(orig);key=d['kind'],d['num']
  if d.get('future') or seconds(d.get('year'))>time.localtime().tm_year:continue
  distinct=key+(d.get('season'),d.get('episode'))if d['kind']=='episode'else key
  if distinct in used or (seed and d['num']==seed['num']):continue
  used.add(distinct);d['remain']=d.get('duration',0)
  watch=d.get('played',0) or key in seen
  if mode=='continue':
   progress=d.get('elapsed') or (resume.get(key,0) if d['kind']=='movie' else 0)
   if not progress and not d.get('nextup'):continue
   if progress and d['remain']:d['remain']=max(d['remain']-progress,0)
   if not d['remain']:continue
  elif mode=='he':
   if not d.get('he'):continue
  elif watch or key in resume or d.get('elapsed'):continue
  if limit and (not d['remain'] or d['remain']>limit*60):continue
  matches=[(weights[g],g)for g in d['genres'] if weights[g]]
  top=max(matches)[1] if matches else ''
  if seed and not top:continue
  score=sum(min(5,z)for z,g in matches)+3*(key in stars)
  reason='מתוך המועדפים' if key in stars else ('לפי הטעם שלכם  ·  '+top if top else 'מתוך הבחירות במסך הבית')
  if seed:reason='עוד בקטגוריית '+top
  if mode=='continue':
   reason=('הפרק הבא  ·  עונה %d  ·  פרק %d'%(d['season'],d['episode'])) if d.get('nextup')else 'נותרו עוד %d דקות'%math.ceil(d['remain']/60)
   reason+='  ·  סיום משוער '+time.strftime('%H:%M',time.localtime(time.time()+d['remain']))
  if mode=='he':reason=d['he']
  if limit and mode in ('taste','related') and d['remain']:reason+='  ·  סיום משוער '+finish(d['remain'])
  if mode=='pair':reason='בחירה פרטית לכל אחד'
  if mode=='channel':reason='בתור הצפייה האישי'
  d.update(reason=reason,score=score)
  ranked.append((0 if mode in ('continue','pair') else -score,pos,d))
 return [d for _,__,d in sorted(ranked,key=lambda row:(row[0],0 if mode in ('continue','pair')or re.search('[א-ת]',row[2].get('title','')) else 1,row[1]))]

def match(first,second):
 # Each ballot can order its favourites. Prefer the closest agreement.
 return sorted(set(first)&set(second),key=lambda n:(max(first.index(n),second.index(n)),first.index(n)+second.index(n),str(n)))

def eco(total,cpu,free):
 def mb(t):
  m=re.match(r'\s*([\d.]+)\s*(GB|MB|MiB|GiB)?',str(t),re.I)
  if not m:return 0
  try:return float(m.group(1))*(1024 if (m.group(2)or '').lower().startswith('g')else 1)
  except ValueError:return 0
 ram=mb(total);left=mb(free)
 return (0<ram<=3072 or 0<(cpu or 0)<=2 or (0<left<340 and 0<ram<=6144))

def cue_shift(label):
 # Kodi shows a positive SubtitleDelay when captions are brought forward.
 # Translate the native display value into a shift of the file's timestamps.
 value=str(label or '').strip().replace('\u2212','-').replace('\u200e','').replace('\u200f','')
 m=re.fullmatch(r'([+-]?\d{1,4}(?:[.,]\d{1,6})?)\s*(?:s|sec|seconds?|שנ(?:יות|[׳\x27])?)?',value,re.I)
 if not m:return None
 seconds=float(m.group(1).replace(',','.'))
 return -seconds if seconds else 0.0

def captions(path,until,delay=0.0):
 import html
 # End time, not start time, is the spoiler boundary.
 try:
  if os.stat(path).st_size>2500000:return []
  raw=Path(path).read_bytes()
  try:s=raw.decode('utf-8-sig')
  except UnicodeError:s=raw.decode('cp1255','replace')
 except OSError:return []
 def ts(x):
  a=x.replace(',','.').split(':')
  return sum(float(v)*(60**i)for i,v in enumerate(reversed(a)))+delay
 out=[]
 for block in re.split(r'\n[ \t]*\n',s.replace('\r','')):
  m=re.search(r'(?m)^((?:\d{1,2}:)?\d\d:\d\d[.,]\d{3})\s*-->\s*((?:\d{1,2}:)?\d\d:\d\d[.,]\d{3})[^\n]*\n',block)
  if not m:continue
  start,end=map(ts,m.groups())
  if not start<end<=until or end<=0:continue
  start=max(0.0,start)
  text=' '.join(html.unescape(re.sub(r'<[^>]*>|\{[^}]*\}|\[[^\]]*\]','',block[m.end():])).split())
  if len(text)>2 and re.search('[א-ת]',text) and (not out or text!=out[-1][2]):out.append((start,end,text[:156]))
 return sorted(out)

def highlights(lines,count=5):
 # Extractive checkpoints. Never generate dialogue and never read beyond the cutoff.
 if len(lines)<=count:return lines
 freq=Counter()
 stop={'אני','אתה','אנחנו','אותו','שלי','שלך','אבל','הוא','היא','משהו','אתם','שזה','אין','למה','יותר','בסדר','כאן','בוא'}
 def words(s):return set(re.findall('[א-ת]{3,}',s))-stop
 for _,__,s in lines:freq.update(words(s))
 def key(r):
  s=r[2];v=words(s)
  return (sum(min(freq[w],5)for w in v)/math.sqrt(max(1,len(v)))+2*(15<len(s)<86)-2*s.endswith('?'))
 return [max(lines[j*len(lines)//count:(j+1)*len(lines)//count],key=key)for j in range(count)]


# No provider lookup. Kodi can display 3600 seconds when POV has no runtime.
SLOTS=(0,30,45,60,90,120,150,180)
def apply_catalog(items,db,now=None):
 import datetime
 today=datetime.date.fromtimestamp(time.time() if now is None else now)
 ids={e['num']for e in items if e['kind']=='movie'}
 seasons={e['num']+'_'+str(e['season'])for e in items if e['kind']=='episode'}
 lookup={}
 if ids:
  sql="SELECT tmdb_id,meta FROM metadata WHERE db_type='movie' AND tmdb_id IN ("+','.join('?' for _ in ids)+") AND length(meta)<600000"
  for ident,raw in rows(db,sql,tuple(ids)):
   data=obj(raw)
   if data and str(data.get('tmdb_id',ident))==str(ident):lookup[('movie',str(ident))]=data
 if seasons:
  sql='SELECT tmdb_id,meta FROM season_metadata WHERE tmdb_id IN ('+','.join('?' for _ in seasons)+') AND length(meta)<1500000'
  for ident,raw in rows(db,sql,tuple(seasons)):
   try:entries=json.loads(raw)
   except (ValueError,TypeError,RecursionError):continue
   if not isinstance(entries,list):continue
   for data in entries:
    if isinstance(data,dict)and seconds(data.get('episode')):
     lookup[('episode',str(ident),seconds(data.get('episode')))]=data
 for d in items:
  if d['kind']not in ('movie','episode'):continue
  key=('movie',d['num']) if d['kind']=='movie'else('episode',d['num']+'_'+str(d['season']),d['episode'])
  record=lookup.get(key,{})
  raw=str(record.get('premiered') or d.get('premiered')or '')[:10]
  try:future=(datetime.date.fromisoformat(raw) if len(raw)==10 and raw[4]==raw[7]=='-' and raw.isascii() else datetime.datetime.strptime(raw,'%Y-%m-%d').date())>today
  except (TypeError,ValueError):future=seconds(d.get('year'))>today.year
  d['future']=future
  runtime=seconds(record.get('duration'))
  if not record:
   runtime=seconds(d.get('duration'))
   if runtime==3600:runtime=0
  # Ignore missing/implausible runtimes for timed recommendations and ETA.
  d['duration']=runtime if 0<runtime<=86400 else 0
  if d.get('pct'):d['elapsed']=d['duration']*min(100,d['pct'])//100
 return items

def time_groups(items):
 # Input is already deduplicated, ranked and filtered by profile and genre.
 return {minutes:[d for d in items if not minutes or 0<d['remain']<=minutes*60]for minutes in SLOTS}
def preferred_slot(groups,previous):
 if previous in SLOTS and previous:return SLOTS.index(previous)
 return next((n for n in (4,5,6,7) if groups[SLOTS[n]]),0)
def finish(seconds_left,now=None):
 if not seconds_left:return ''
 now=time.time()if now is None else now
 return time.strftime('%H:%M',time.localtime(math.ceil((now+seconds_left)/60)*60))


def current_records(raw,now=None):
 now=time.time()if now is None else now
 if not isinstance(raw,list):return []
 def good(r):
  if not isinstance(r,dict)or not re.fullmatch(r'[0-9a-f]{24}',str(r.get('k',''))):return False
  if not isinstance(r.get('ts'),(int,float))or not 0<=now-r['ts']<2592000:return False
  if type(r.get('ep'))!=int or r['ep']<=0 or not isinstance(r.get('cues'),list):return False
  if not 1<=len(r['cues'])<=5:return False
  for item in r['cues']:
   if not isinstance(item,(list,tuple))or len(item)!=3:return False
   a,b,t=item
   if not(isinstance(a,(int,float))and isinstance(b,(int,float))and 0<=a<b<360000 and isinstance(t,str)and t.strip()and len(t)<=200):return False
  return True
 return [r for r in raw if good(r)][:18]
def recap_list(records,series,season,episode,legacy,now=None):
 # A version-one consent covered the immediate successor only.
 previous={};seen=set()
 for r in current_records(records,now):
  old=r.get('format',1)==1
  if old:
   if not legacy or r['k']!=legacy or r['ep']!=episode-1:continue
   num=season
  else:
   if r.get('format')!=2 or not series or r['k']!=series:continue
   num=r.get('s')
   if type(num)!=int or num<1:continue
  key=num,r['ep']
  if key>=(season,episode)or key in seen:continue
  previous[key]=r;seen.add(key)
 return [(key,previous[key])for key in sorted(previous,reverse=True)[:3]]


def tmdb_art(url):
 return url if isinstance(url,str) and re.fullmatch(r'https://image\.tmdb\.org/t/p/(?:[hw]\d+|original)/[\w.-]{2,130}\.(?:jpg|png|webp)',url)else ''

def credit_key(name,image):
 photo=tmdb_art(image)
 if isinstance(name,str) and name.strip() and photo:return name.strip().casefold(),photo.rsplit('/',1)[1]

def credit_index(db,origin,actors):
 # Read only on request. Cap the query, pictures and matches even for a large cache.
 lookup={key:[] for key in (credit_key(a['name'],a['face']) for a in actors) if key}
 if not lookup:return lookup
 today=time.strftime('%Y-%m-%d');seen={origin}
 for kind,num,raw in rows(db,"SELECT db_type,tmdb_id,meta FROM metadata WHERE db_type IN ('movie','tvshow') AND length(meta)<180000 ORDER BY rowid DESC LIMIT 140"):
  num=str(num)
  if (kind,num)in seen or not re.fullmatch('[0-9]{1,10}',num):continue
  m=obj(raw);cast=m.get('cast');year=seconds(m.get('year'))
  if not isinstance(cast,list)or not tmdb_art(m.get('poster'))or not isinstance(m.get('title'),str)or not m['title'].strip():continue
  if year>int(today[:4]) or str(m.get('premiered') or '')[:10]>today:continue
  seen.add((kind,num))
  keys={credit_key(c.get('name'),c.get('thumbnail')) for c in cast[:120] if isinstance(c,dict)}
  for key in keys & lookup.keys():
   if len(lookup[key])<20:lookup[key].append(dict(kind=kind,num=num,title=m['title'],poster=m['poster'],year=str(year or '')))
 return lookup


def schedule(items,minutes=0,kind='all'):
 """Respect input order, one entry per series. Skip gaps instead of guessing run times."""
 queue=[];seen=set();total=0
 for d in items:
  k=d.get('kind')
  if k not in ('movie','episode')or kind not in ('all',k):continue
  key=(k,d.get('num'))
  if key in seen or d.get('future')or d.get('played')or seconds(d.get('pct'))>=100:continue
  if k=='episode' and not seconds(d.get('episode')):continue
  remaining=seconds(d.get('remain'))
  if not 0<remaining<=86400:continue
  seen.add(key)
  if minutes and total+remaining>minutes*60:continue
  total+=remaining;queue.append(d)
  if len(queue)>=5:break
 return queue


# History refers to the public build chart, never to viewing history.
WEEK=7*24*3600
def chart(items):
 if not isinstance(items,list) or len(items)!=10:return []
 ids=[str(x)for x in items if type(x) in (str,int) and re.fullmatch('[1-9][0-9]{0,9}',str(x))]
 return ids if len(set(ids))==10 else []

def roll_chart(previous,items,stamp,now):
 values=chart(items)
 if not values or type(stamp)!=int or not 0<=now-stamp<WEEK:return None
 prev=previous if type(previous)==dict else {}
 latest=chart(prev.get('ids'));when=prev.get('at')
 new=dict(ids=values,at=stamp)
 if not latest or type(when)!=int or when<=0 or now-when>=WEEK:return new
 if stamp<when or (stamp==when and values!=latest):return None
 if values!=latest:
  new.update(before=latest,since=when)
 else:
  before=chart(prev.get('before'));since=prev.get('since')
  if before and before!=latest and type(since)==int and 0<since<when and now-since<WEEK:new.update(before=before,since=since)
 return new

def movement(s,ident,rank):
 if type(s)!=dict or type(rank)!=int or not 1<=rank<=10:return ''
 current=chart(s.get('ids'));before=chart(s.get('before'))
 if not before or not current or current[rank-1]!=str(ident):return ''
 if str(ident)not in before:return 'new'
 diff=before.index(str(ident))+1-rank
 return ('up' if diff>0 else 'down')+str(abs(diff)) if diff else ''


def describe_move(delta):
 if delta=='new':return 'כניסה לעשירייה'
 if not re.fullmatch('(up|down)[1-9]',delta):return ''
 n=int(delta[-1])
 unit='מקום אחד' if n==1 else 'שני מקומות' if n==2 else '%d מקומות'%n
 return ('עלייה של ' if delta.startswith('up')else 'ירידה של ')+unit



# Keep the start of a Hebrew line. Kodi's default overflow can hide the first word.
# Width envelope for the installed Hebrew UI fonts and the alternate font.
_HE_ADV=(67,61,45,59,64,32,39,64,65,34,59,56,60,66,66,32,44,70,62,64,66,58,58,66,59,86,66)
def _advance(c):
 if 'א'<=c<='ת':return _HE_ADV[ord(c)-1488]
 if c in " .,:;!/'׳־|-":return 34
 if c in 'ilI()[]':return 38
 if c in 'MWwm%@…':return 104
 if c.isdigit():return 64
 if 'a'<=c<='z':return 68
 if 'A'<=c<='Z':return 83
 return 102
def width33(text):
 return sum(map(_advance,text))
def fit33(text,limit,lines=1):
 # Wrap at word boundaries. The full label remains available to the action.
 s=' '.join((text or '').split())
 if not s or limit<120 or lines<1:return ''
 result=[]
 for n in range(lines):
  total=width33(s)
  if total<=limit:
   result.append(s);break
  # Balance a two-line heading so the last word is not stranded.
  if lines-n==2 and total<=2*limit:
   score=total;best=0;used=0
   for j,c in enumerate(s):
    if c==' ' and used<=limit and total-used-_advance(' ')<=limit:
     cost=abs(2*used-total)
     if cost<score:score,best=cost,j
    used+=_advance(c)
    if used>limit:break
   if best:
    result.extend([s[:best],s[best+1:]]);break
  space=limit-(110 if n+1==lines else 0)
  cut=0;word=0
  for j,c in enumerate(s):
   space-=_advance(c)
   if space<0:break
   cut=j+1
   if c==' ':word=j
  if word:cut=word
  result.append(s[:cut].rstrip(' ·־-')+('…' if n+1==lines else ''))
  s=s[cut:].lstrip(' ·־-')
  if not s:break
 return '\n'.join(result)


# Kodi sends a fast stroke as Swipe, sometimes preceded by Begin and Pan.
# A slower drag may only have Begin/Pan/End. Commit one move per stroke.
_SWIPE_KEYS = {511: 2, 521: 1, 531: 4, 541: 3}


def _touch_point(action):
    try:
        x, y = action.getAmount1(), action.getAmount2()
        if math.isfinite(x) and math.isfinite(y) and x >= 0 and y >= 0 and (x > 1 or y > 1):
            return x, y
    except (AttributeError, TypeError, ValueError, RuntimeError):
        pass


def _touch_height():
    # Kodi delivers display pixels, while these dialogs use 1080 design units.
    try:
        import xbmcgui
        height = xbmcgui.getScreenHeight()
        if isinstance(height, (int, float)) and height > 0:
            return height
    except (ImportError, AttributeError, RuntimeError):
        pass
    return 1080


def search_board(window):
    import board43
    u=getattr(window,'u',None)
    if u is None:
        import onyx21
        u=onyx21.context23()
    if u.allowed():board43.shortcut(u)

def _search_focus(w,active):
    w._top47=active
    w.setProperty('search47','1' if active else '')



def _header_key(w,key):
    """Make search reachable with just arrows and OK. Back restores the current selection."""
    name=type(w).__name__
    if getattr(w,'_top47',False):
        if key in (1,2,3,104):return True
        if key in (4,7,9,10,11,92,105,117,216,247,501,100,101,411):
            _search_focus(w,False)
            for prop,value in getattr(w,'_previous47',()):
                w.setProperty(prop,value)
            w._previous47=[]
            if key in (7,11,117):
                search_board(w)
                if name=='Planner':w.reload_requests()
            return key not in (501,100,101,411)
        return False
    if key!=3:return False
    if name=='Planner':top=w.focus=='mode'
    elif name=='Weekly':top=w.button is not None
    elif name=='Arrivals':top=w.focus=='mode'
    elif name=='Discover':top=w.nav=='top'
    elif name=='Shelf':top=w.pos==0
    elif name=='TimeBoard':top=w.index==0
    elif name=='Desk':top=w.focus>0 and not w.gate and not w.winner
    elif name=='Program':top=w.focus>=0
    elif name=='Credits':top=w.focus=='actors'
    else:return False
    if top:
        if hasattr(w,'getProperty'):
            fields={'Planner':'high','Arrivals':'hot','Discover':'top','Weekly':'tab'}
            field=fields.get(name,'on')
            names=[field] if field in ('top','tab') else [field+str(i) for i in range(8)]
            w._previous47=[(n,w.getProperty(n)) for n in names if w.getProperty(n)]
            for prop,_ in w._previous47:w.clearProperty(prop)
        _search_focus(w,True)
    return top

def media_key(window, action):
    # RightClick is Kodi's default touchscreen long press. ContextMenu comes
    # from the remote. Consume the event once, without also selecting a tile.
    key = action.getId()
    if _header_key(window,key):return 0,None
    if key==11 and type(window).__name__ in ('Desk','Program','Credits','TimeBoard','Arrivals','Planner','Discover','Shelf','Weekly','Tonight'):
        search_board(window)
        if type(window).__name__=='Planner':window.reload_requests()
        return 0,None
    if key in (101, 411, 117) and hasattr(window, 'hold'):
        if getattr(window,'_drag44',None) and window._drag44.active:return 0,None
        if getattr(window,'_guard44',0)>time.monotonic() and key!=117:return 0,None
        window.hold(action)
        return 0, None
    return nav_key(window, action)


def nav_key(window, action):
    """Return the existing navigation key and touch start Y (None for remote).
    -1 means a directional swipe without coordinates. Use current focus then.
    """
    key = action.getId()
    if not 500 <= key <= 599:
        if getattr(window,'_drag44',None) and key in (1,2,3,4,5,6,7,9,10,92,216):
            import motion44
            motion44.clean(window)
        return key, None
    try:
        import motion44
        handled=motion44.gesture(window,key,_touch_point(action),_touch_height() if key==501 else getattr(window,'_touch_height',None) or _touch_height())
        if handled is not None:return handled
    except (ImportError,AttributeError,TypeError,ValueError,RuntimeError,SystemError,IndexError):
        window._drag44=None
    if key == 501:
        window._touch_start = _touch_point(action)
        window._touch_used = False
        window._touch_height = _touch_height()
        return 0, None
    if key in (505, 599):
        window._touch_start = None
        window._touch_used = False
        return 0, None
    if key in (502, 503):
        window._touch_used = True
        return 0, None
    if getattr(window, '_touch_used', False):
        return 0, None
    point = getattr(window, '_touch_start', None)
    if key == 504:
        if not point:
            return 0, None
        current = _touch_point(action)
        if not current:
            return 0, None
        dx, dy = current[0] - point[0], current[1] - point[1]
        if max(abs(dx), abs(dy)) < max(24, window._touch_height * .075):
            return 0, None
        if abs(dx) > 1.5 * abs(dy):
            key = 1 if dx > 0 else 2
        elif abs(dy) > 1.5 * abs(dx):
            key = 3 if dy > 0 else 4
        else:
            return 0, None
    elif key in _SWIPE_KEYS:
        key = _SWIPE_KEYS[key]
    else:
        return 0, None
    if point:
        window._touch_used = True
        return key, point[1] * 1080 / window._touch_height
    point = _touch_point(action)
    return key, point[1] * 1080 / _touch_height() if point else -1


def vertical_key(key, touch):
    # Horizontal swipes step through a column too. Never borrow Left/Right
    # shortcuts that edit a queue, arm deletion, or jump to the far end.
    if touch is not None and key in (1, 2):
        return 4 if key == 1 else 3
    return key


def held_slot(window, action, first, size, focused):
    """Resolve the actual held tile, independent of the previous selection."""
    if action.getId() == 117:  # remote / keyboard
        return focused
    pt = _touch_point(action)
    if not pt:
        return -1
    try:
        import xbmcgui
        x = pt[0]*1920 / max(1, xbmcgui.getScreenWidth())
        y = pt[1]*1080 / _touch_height()
        for n in range(size):
            c = window.getControl(first+n)
            left, top = c.getPosition()
            if left <= x < left+c.getWidth() and top <= y < top+c.getHeight():
                return n
    except (RuntimeError, AttributeError, ValueError, TypeError):
        pass
    return -1


def favorite_action(u, item):
    """POV owns the add/remove prompt. Never modify its database here."""
    from urllib.parse import urlencode
    ident = str(item.get('num', ''))
    kind = item.get('kind')
    name = u.clean(item.get('series') or item.get('title', ''))
    if kind == 'episode':
        kind = 'tvshow'
        if not item.get('series'):
            return
    if kind not in ('tvshow', 'movie') or not name or not re.fullmatch('[1-9][0-9]{0,8}', ident):
        return
    if u.allowed():
        query = urlencode(dict(mode='favorites_choice', mediatype=kind, tmdb_id=ident, title=name))
        u.call('RunPlugin("plugin://plugin.video.pov/?'+query+'")')


def media_menu(u, item, choose, extra=None):
    import xbmcgui
    if not u.allowed():
        return
    title = u.clean(item.get('series') or item.get('title', ''))
    opts = []
    if item.get('kind') in ('movie', 'tvshow') or item.get('series'):
        opts.append(('מועדפי POV', lambda: favorite_action(u, item)))
    if choose:
        label = 'לעונות הסדרה' if item.get('kind') == 'tvshow' else 'בחירה'
        opts.append((label, choose))
    if extra:
        opts.append(extra)
    if not opts:
        return
    def add(row=None):
        import board43
        board43.shortcut(u,row)
    if re.fullmatch('[1-9][0-9]{0,8}',str(item.get('num',''))) and (item.get('kind') in ('movie','tvshow') or item.get('series')):
        opts.append(('הוספה לשמורים, למעקב או לשילוב', lambda:add(item)))
    opts.append(('חיפוש והוספה לפי שם',add))
    i = xbmcgui.Dialog().select(title, [entry[0] for entry in opts])
    if 0 <= i < len(opts) and u.allowed():
        opts[i][1]()
