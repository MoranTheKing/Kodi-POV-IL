"""Direct manipulation of native Kodi groups. Loaded only for gestures."""
import math
import time

# Window class, width, visible slots, selection, first rendered item, row boundary.
ROWS={
    'Cinema':(292,6,'index','start',650),
    'Board':(295,6,'pos','base',560),
    'Tonight':(354,5,'idx','start',604),
    'Discover':(357,5,'idx','start',500),
    'Weekly':(360,5,'index','start',590),
    'Arrivals':(350,5,'pos','base',490),
    'Desk':(294,6,'slot','slot',550),
}
# Dialog IDs are local to each XML. Lists retain their original vertical and shortcut logic.
SPLITS={'Planner':148,'Program':255,'Credits':650,'Shelf':851}
SUPPORTED=set(ROWS)|set(SPLITS)|{'TimeBoard','Jump','Recap','Transcript','Align'}
def area(w,y):
    name=type(w).__name__
    if name not in SUPPORTED or getattr(w,'zapping',False):return None
    if name=='Board' and y>=0 and y<135:return 4897,None
    if name=='Tonight' and getattr(w,'compare',False):return 4896,None
    if name=='Desk':
        if getattr(w,'gate',False):return None
        if getattr(w,'winner',False):return 4896,None
    if name in ROWS:
        row=ROWS[name]
        if 0<=y<row[4]:return 4898,None
        return 4899,row if getattr(w,'items',None) and not getattr(w,'pending',False) else None
    if name in SPLITS:
        if name=='Planner' and getattr(w,'mode',0)==2:return 4898,None
        return (4898 if 0<=y<SPLITS[name] else 4899),None
    return 4899,None

def animate(control,x,low):
    # Kodi runs the settling motion at its own render cadence. No Python timer or polling.
    try:
        control.setPosition(0,0)
        if not low and abs(x)>3:
            start=round(max(-390,min(390,x)))
            control.setAnimations([('Conditional','effect=slide condition=true start=%d,0 end=0,0 time=%d tween=cubic easing=out reversible=false'%(start,140+min(100,abs(start)//3)))])
        else:control.setAnimations([])
    except (RuntimeError,AttributeError,TypeError,SystemError):pass

def limit(v,a,b):return min(b,max(a,v))

class Drag:
    def __init__(self,w,x,y,control,row,low):
        self.c=control
        self.row=row
        self.x=x
        self.y=y
        self.low=low
        self.active=False
        self.dx=self.display=0
        self.t=time.monotonic()
        self.speed=0
        self.current=0
        if row:
            _,_,index,base,_=row
            self.first=int(getattr(w,base,0))
            self.selection=int(getattr(w,index,0))
            self.source=w.items
            self.count=len(w.items)
        else:self.count=0

    def live(self,w):
        return not self.row or (len(w.items)==self.count and (w.items is self.source or type(w).__name__=='Weekly') and not getattr(w,'pending',False))
    def choose(self,w,n):
        stride,slots,index,base,_=self.row
        high=max(0,self.count-slots) if index!=base else self.count-1
        target=limit(self.selection+n,0,self.count-1)
        first=limit(self.first+n,0,high)
        if target>=first+slots:first=target-slots+1
        if target<first:first=target
        if target!=getattr(w,index) or first!=getattr(w,base):
            name=type(w).__name__
            setattr(w,index,target)
            setattr(w,base,first)
            if name=='Board':w.zone=2
            elif name in ('Tonight','Discover'):w.nav='row'
            elif name in ('Weekly','Cinema'):w.button=None
            elif name=='Arrivals':w.focus='list'
            elif name=='Desk':w.focus=0
            w._anchor44=(target,first)
            if name=='Weekly':w.draw()
            else:w.paint()
        self.current=n
        return (getattr(w,base)-self.first)*stride

    def move(self,w,x):
        now=time.monotonic()
        dx=x-self.x
        dt=now-self.t
        if dt>.001:
            speed=limit((dx-self.dx)/dt,-3800,3800)
            self.speed=.65*speed+.35*self.speed if dt<.115 else 0
        self.dx=dx
        self.t=now
        if not self.active:
            self.active=True
            try:self.c.setAnimations([])
            except (AttributeError,RuntimeError,TypeError):pass
        if self.row:
            stride=self.row[0]
            delta=limit(int(math.copysign(math.floor(abs(dx)/stride+.5),dx)),-6,6)
            shift=self.choose(w,delta) if delta!=self.current else (getattr(w,self.row[3])-self.first)*stride
            offset=dx-shift
            # Apply rubber-band resistance at a boundary, including short or empty rows.
            if abs(offset)>stride*.5 or (self.first==0 and dx<0) or self.count<=self.row[1]:
                offset=math.copysign(min(86,abs(offset)*.24),offset)
        else:offset=limit(dx*.32,-92,92)
        if self.low:offset*=.55
        offset=round(offset)
        if abs(offset-self.display)>=2:
            self.c.setPosition(offset,0)
            self.display=offset

    def finish(self,w,abort=False):
        offset=self.display
        if not abort and self.row and self.active and self.live(w):
            stride=self.row[0]
            boost=0 if self.low or time.monotonic()-self.t>.09 or self.speed*self.dx<0 else limit(self.speed*.135,-stride*1.35,stride*1.35)
            movement=self.dx+boost
            steps=int(math.floor(abs(movement)/stride+.5))
            if abs(self.dx)>=62:steps=max(1,steps)
            steps=int(math.copysign(min(steps,6),movement))
            previous=getattr(w,self.row[3])
            if self.current!=steps:
                self.choose(w,steps)
                offset-=(getattr(w,self.row[3])-previous)*stride
        if self.active:animate(self.c,offset,abort or self.low)
        if not abort and self.active and not self.row and abs(self.dx)>=62:
            return (1 if self.dx>0 else 2),self.y
        return 0,None

def clean(w,abort=True):
    gesture=getattr(w,'_drag44',None)
    if gesture is None:return
    w._drag44=None
    if gesture.active:w._guard44=time.monotonic()+.16
    return gesture.finish(w,abort)

def gesture(w,k,point,height):
    if not hasattr(w,'getControl') or type(w).__name__ not in SUPPORTED:return
    scale=1080/max(1,height)
    d=getattr(w,'_drag44',None)
    if k==501:
        clean(w)
        w._guard44=0
        w._ignore44=False
        if point:
            x,y=point[0]*scale,point[1]*scale
            target=area(w,y)
            if target:
                import xbmc
                low=bool(xbmc.getCondVisibility('Skin.HasSetting(Onyx2LowMotion)'))
                w._drag44=Drag(w,x,y,w.getControl(target[0]),target[1],low)
        return
    if k in (502,503,505):
        clean(w)
        w._ignore44=True
        return
    if k==599:
        w._ignore44=False
        if d and d.active:
            w._touch_start=None
            w._touch_used=False
            return clean(w,False)
        clean(w)
        return
    if getattr(w,'_ignore44',False):return 0,None
    if d and not d.live(w):
        clean(w)
        w._ignore44=True
        return 0,None
    if k==504 and d and point:
        x,y=point[0]*scale,point[1]*scale
        dx,dy=x-d.x,y-d.y
        if not d.active:
            if getattr(w,'_touch_used',False):return 0,None
            if max(abs(dx),abs(dy))<13:return 0,None
            if abs(dy)>abs(dx)*1.35:
                clean(w)
                return
            if abs(dx)<abs(dy)*1.45:return 0,None
        d.move(w,x)
        return 0,None
    if k in (511,521,531,541):
        if d and d.active:
            result=clean(w,False)
            w._touch_used=True
            return result
        if k in (511,521) and not getattr(w,'_touch_used',False):
            target=area(w,point[1]*scale if point else -1)
            if target:
                import xbmc
                low=xbmc.getCondVisibility('Skin.HasSetting(Onyx2LowMotion)')
                if not low:animate(w.getControl(target[0]),-78 if k==521 else 78,False)
        clean(w)
