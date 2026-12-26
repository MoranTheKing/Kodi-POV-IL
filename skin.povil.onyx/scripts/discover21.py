"""Catalog browser, loaded only on a user action. Reuses the local screen and player."""
from studio_core21 import media_key
import threading,time,re
import xbmc,xbmcgui
from catalog22 import Catalog,provider,merge,arrange,today,text,key
from discover_local22 import MOODS,KINDS,read,select,names,finish,jump
from five_about import about

def summary(t):
 t=text(t,500)
 if len(t)>117:t=t[:116].rsplit(' ',1)[0].rstrip(',.– ')+'…'
 return t
def explain(d,local):
 if not d:return ''
 if d.get('why'):return 'במשותף   ·   '+d['why']
 if d.get('source')=='rec':return 'לפי מה שבחרתם'
 if local:return 'מהסרטים והסדרות ששמורים במכשיר'
 return 'סרט' if d['kind']=='movie' else 'סדרה'
def compact(d):
 if not d:return ''
 meta=[d['year']]+d['gs'][:3]
 if d.get('why')or d.get('source')=='rec' or not d.get('source'):meta.insert(0,'סרט'if d['kind']=='movie'else'סדרה')
 if 300<=d['duration']<=43200:
  meta.extend([str(round(d['duration']/60))+' דקות','מסיימים ב־'+finish(d['duration'])])
 line='   ·   '.join(s for s in meta if s)
 if len(line)>72:line='   ·   '.join(s for s in meta[:-1]if s)
 return line

class Discover(xbmcgui.WindowXMLDialog):
 def setup(self,u,origin,loader=provider):
  self.u=u;self.origin=origin;self.loader=loader;self.db=u.pov/'metacache.db'
  self.mode=0;self.kind=0;self.year=0;self.page=1;self.result=None
  self.items=[];self.idx=self.start=0;self.nav='row';self.more=False
  self.pending=False;self.closed_flag=False;self.ticket=0;self.request=None
  self.cond=threading.Condition();self.lock=threading.RLock();self.worker=None
  self.local=False;self.partial=False;self.failed=False;self.memo=None;self.positions={}
 def valid(self):
  return not self.closed_flag and self.u.same()and not self.u.child()and not (self.u.root/'povil.child-profile').exists()
 def shutdown(self):
  with self.cond:
   self.closed_flag=True;self.ticket+=1;self.request=None;self.cond.notify_all()
 def leave(self):
  self.shutdown();self.close()
 def onInit(self):
  self.setFocusId(4411)
  if self.worker is not None:self.paint();return
  self.reload()
  self.worker=threading.Thread(target=self.pump,name='OnyxCatalog',daemon=True)
  self.worker.start()
 def reload(self,delay=0,keep=False):
  if not self.valid():return
  self.pending=True;self.local=False;self.failed=False;self.partial=False;self.more=False
  if not keep:self.idx=0;self.items=[]
  with self.cond:
   self.ticket+=1
   self.request=(self.ticket,(self.mode,self.kind,self.year,self.page),time.monotonic()+delay)
   self.cond.notify()
  self.paint()
 def pump(self):
  # Only one in-flight request. Keep at most one outstanding selection.
  catalog=None
  while True:
   with self.cond:
    if self.closed_flag:return
    if self.request is None:
     self.cond.wait(.5)
     if self.u.mon.abortRequested():return
     continue
    ticket,q,due=self.request
    if due>time.monotonic():
     self.cond.wait(max(0,due-time.monotonic()));continue
    self.request=None
   def valid():return ticket==self.ticket and self.valid()and not self.u.mon.abortRequested()and self.u.allowed()
   try:
    if not valid():continue
    if catalog is None:catalog=Catalog(self.loader(self.u))
    rows,more,errors,sources=catalog.page(q,self.origin,valid)
    if not valid():continue
    if rows:
     saved=read(self.db,keys=[key(d)for d in rows])
     rows=arrange(merge(rows,saved,self.origin),self.origin)
   except InterruptedError:continue
   except Exception:rows,more,errors,sources=[],False,1,0
   if not valid():continue
   local=not sources or not rows and errors
   if local and q[3]==1:
    try:
     if self.memo is None:self.memo=read(self.db)
     pool=[d for d in self.memo if not q[2]or d['year']==str(q[2])]
     rows=select(pool,self.origin,q[0],q[1])
    except Exception:rows=[]
   if not valid():continue
   with self.lock:
    if ticket!=self.ticket or not self.valid():continue
    self.items=rows;self.idx=next((n for n,d in enumerate(rows)if key(d)==self.positions.get(q)),0);self.more=more;self.partial=bool(errors)and not local
    self.failed=bool(errors);self.local=bool(local);self.pending=False
    if not rows:self.nav='top'
    if not self.u.allowed():self.leave();return
    self.paint()
 def paint(self):
  if not self.valid():return
  s=self.setProperty
  cur=self.items[self.idx]if self.items else None
  anchor=getattr(self,'_anchor44',None)
  if anchor and self.idx!=anchor[0]:self._anchor44=anchor=None
  self.start=min(max(0,anchor[1] if anchor else self.idx-2),max(0,len(self.items)-5))
  s('heading','עוד בסגנון של '+self.origin['title'] if self.origin else 'מה מתחשק לראות?')
  s('count','%02d   /   %02d'%(self.idx+1,len(self.items)) if cur else '')
  s('type',(KINDS[self.kind][0] if self.kind else 'סינון')+'   ·   '+(str(self.year) if self.year else 'כל השנים'))
  for n,(name,_)in enumerate(MOODS):
   s('mood'+str(n),name);s('active'+str(n),'1'if self.mode==n else '')
  s('top','1' if self.nav=='top' else '')
  s('loading','1' if self.pending else '')
  s('page',str(self.page));s('next','1'if self.more and not self.pending else '')
  s('prev','1'if self.page>1 and not self.pending else '')
  s('retry','1'if self.failed else '')
  s('total',str(len(self.items)))
  s('browse','עותק מקומי' if self.local else 'חלק מהתוצאות חסרות' if self.partial else 'עמוד  '+str(self.page))
  if self.pending:
   title='מחפשים…';extra='רק רגע';plot=''
  elif not cur:
   title='אין חיבור לרשימה כרגע' if self.failed else 'אין התאמות בעמוד הזה'
   extra='אפשר לנסות שוב או לשנות את הסינון'if self.failed else 'נסו שנה אחרת או מצב רוח אחר'
   plot=''
  else:title=cur['title'];extra=explain(cur,self.local);plot=summary(cur['plot'])
  s('long','1'if len(title)>26 else '');s('name',title);s('bg',cur['bg'] if cur else '')
  about(s,cur,[self.items[k] for k in (self.idx+1,self.idx-1,self.idx+2) if 0<=k<len(self.items)])
  s('meta',compact(cur));s('explain',extra);s('plot',plot)
  if self.nav=='top':hint='ימינה ושמאלה לבחירה    ·    אישור לסינון    ·    למטה לכרזות'
  else:hint='למעלה לסינון   ·   אישור '+('לניגון'if cur and cur['kind']=='movie'else 'לעונות')+'    ·    למטה לעמוד הבא'
  if self.pending:hint='אפשר להמשיך לבחור או לחזור למסך הקודם'
  elif self.failed:hint='לחצו למטה לניסיון נוסף' if self.partial else 'אין חיבור    ·    לחצו למטה כדי לנסות שוב'
  elif not self.more and self.nav=='row':hint=hint.split('    ·    למטה')[0]
  if self.page>1 and not self.pending and self.nav!='top':hint+='   ·   חזרה לעמוד הקודם'
  s('hint',hint)
  for n in range(5):
   j=self.start+n;d=self.items[j] if j<len(self.items)else None
   s('wrap'+str(n),'1'if d and len(d['title'])>18 else '')
   s('data'+str(n),'1'if d else '')
   s('pic'+str(n),d['poster'] if d else '');s('title'+str(n),d['title']if d else '')
   s('focus'+str(n),'1'if d and j==self.idx and self.nav=='row' else '')
 def picker(self):
  choices=['סרטים וסדרות','סרטים','סדרות','שנת יציאה   ·   '+(str(self.year)if self.year else 'כל השנים')]
  options=['kind']*3+['year']
  if self.more:choices.append('לעמוד הבא');options.append('next')
  if self.page>1:choices.append('לעמוד הקודם');options.append('prev')
  if self.failed:choices.append('לנסות שוב');options.append('retry')
  choices.append('איפוס הסינון');options.append('reset')
  i=xbmcgui.Dialog().select('מה להציג?',choices,preselect=self.kind)
  if not 0<=i<len(choices)or not self.valid():return
  choice=options[i]
  if choice=='kind':self.kind=i
  elif choice=='year':
   years=[0]+list(range(int(today()[:4]),1869,-1))
   j=xbmcgui.Dialog().select('שנת יציאה',['כל השנים']+[str(y)for y in years[1:]],preselect=years.index(self.year))
   if not 0<=j<len(years)or not self.valid():return
   self.year=years[j]
  elif choice=='reset':self.kind=self.year=self.mode=0
  elif choice=='retry':self.nav='row';self.reload();return
  else:self.turn(1 if choice=='next'else -1);return
  self.page=1;self.nav='row';self.reload()
 def turn(self,step):
  if self.pending and step>0:return
  if step<0 and self.page<2:return
  if step>0 and (not self.more or self.page>=500):return
  if self.items:
   if len(self.positions)>28:self.positions.pop(next(iter(self.positions)))
   self.positions[(self.mode,self.kind,self.year,self.page)]=key(self.items[self.idx])
  self.page+=step;self.nav='row';self.reload()
 def choose(self):
  if self.items and not self.pending and self.valid()and self.u.allowed():
   item=self.items[self.idx]
   action='לנגן את 'if item['kind']=='movie'else 'לפתוח את העונות של '
   if not xbmcgui.Dialog().yesno('עוד בסגנון' if self.origin else 'לפי מצב הרוח',action+'״'+item['title']+'״?'):
    if self.valid():self.setFocusId(4411);self.paint()
    return
   if self.valid()and self.u.allowed():self.result=item
   self.leave()
 def hold(self,a):
  from studio_core21 import held_slot, media_menu
  with self.lock:
   if not self.valid() or not self.items or self.pending:return
   n=held_slot(self,a,4600,5,self.idx-self.start if self.nav=='row' else -1)
   if not 0<=n<len(self.items)-self.start:return
   self.idx=self.start+n;self.nav='row';self.paint()
   media_menu(self.u,self.items[self.idx],self.choose)
 def onAction(self,a):
  k,touch=media_key(self,a)
  if k not in (1,2,3,4,5,6,7,9,10,92,216):return
  with self.lock:
   if not self.valid():self.leave();return
   if k in (9,10,92,216):
    if self.page>1 and self.nav!='top' and k!=10:self.turn(-1)
    else:self.leave()
    return
   if k==7:
    if self.nav=='top':self.picker()
    else:self.choose()
    return
   if touch is not None:
    if k==4 and self.nav=='row':return
    if k in (1,2):
     if 80<=touch<220:self.nav='top'
     elif touch>=500 and self.items:self.nav='row'
   if k==3:self.nav='top'
   elif k==4:
    if self.pending:self.nav='row';self.paint();return
    if self.failed and (self.nav=='row'or not self.items):self.nav='row';self.reload();return
    if self.nav=='top' and self.items:self.nav='row'
    elif self.more:self.turn(1);return
   elif self.nav=='top':
    self.mode=(self.mode+(1 if k in (1,6)else -1))%len(MOODS)
    self.page=1;self.reload(.28);return
   elif self.items:
    if k==1 and self.idx==len(self.items)-1 and self.more:self.turn(1);return
    if k==2 and self.idx==0 and self.page>1:self.turn(-1);return
    self.idx=max(0,min(len(self.items)-1,self.idx+{1:1,2:-1,5:-5,6:5}[k]))
   self.paint()
 def onClick(self,k):
  if getattr(self,'_drag44',None) and self._drag44.active:return
  if getattr(self,'_guard44',0)>0 and k not in (4550,4701,4499,4681):
      if __import__('time').monotonic()<self._guard44:return
  if k==4979:
   import studio_core21
   studio_core21.search_board(self);return
  with self.lock:
   if not self.valid()or k==4701:self.leave();return
   if k==4702:self.picker();return
   if k in (4703,4704):self.turn(1 if k==4703 else -1);return
   if k==4705 and self.failed:self.nav='row';self.reload();return
   if 4500<=k<4506:
    self.mode=k-4500;self.nav='row';self.page=1;self.reload(.1);return
   if 4600<=k<4605 and self.start+k-4600<len(self.items):
    if self.nav=='row' and self.idx==self.start+k-4600:self.choose();return
    self.idx=self.start+k-4600;self.nav='row';self.paint()

def discover(u,related):
 def current():return (u.get('ListItem.DBType'),u.get('ListItem.UniqueID(tmdb)'))
 source=current() if related else None
 def valid():
  if not u.allowed():return False
  if related:return xbmcgui.getCurrentWindowDialogId()==12003 and current()==source and source[0]in ('movie','tvshow') and bool(re.fullmatch('[1-9][0-9]{0,9}',source[1]))
  return u.p('povil.tab')=='search'and u.vis('Window.IsActive(home)')
 if not valid():return
 seed=None
 if related:
  saved=read(u.pov/'metacache.db',keys=[source])
  seed=saved[0]if saved else dict(kind=source[0],num=source[1],title=text(u.get('ListItem.Title')),gs=names(u.get('ListItem.Genre')),actors=set())
 if not valid():return
 win=Discover('OnyxDiscover21.xml',u.tr('special://skin/'),'Default','1080i')
 win.setup(u,seed)
 try:win.doModal();item=win.result
 finally:win.shutdown()
 del win
 if not item or not valid():return
 if related:
  u.call('Dialog.Close(movieinformation)');xbmc.sleep(340)
  if xbmcgui.getCurrentWindowDialogId()==12003:return
 if u.allowed():u.open_item(item)
