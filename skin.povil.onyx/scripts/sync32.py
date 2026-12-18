"""Guided alignment for a single verified Hebrew track. Only explicit saves change local suggestions."""
from studio_core21 import nav_key, vertical_key
import hashlib
import json
import math
import re
import time
from statistics import median

import xbmc
import xbmcgui
from studio_core21 import fit33,captions, cue_shift, digest, load, obj, stamp


def model(points):
    """Model delay = intercept + slope * cue. Require independent time windows."""
    bins = {}
    for row in points:
        if not isinstance(row,(list,tuple)) or len(row)!=2:
            continue
        t, d = row
        if all(type(v) in (float, int) and math.isfinite(v) for v in (t, d)) and 0 < t < 86400 and abs(d) <= 8:
            bins[int(t // 45)] = t, d
    samples = sorted(bins.values())[-12:]
    if len(samples) < 4 or samples[-1][0] - samples[0][0] < 240:
        return
    slope = median((b[1]-a[1])/(b[0]-a[0]) for i,a in enumerate(samples) for b in samples[i+1:] if b[0]-a[0] > 35)
    base = median(d - slope*t for t,d in samples)
    if abs(slope) > .045 or abs(slope)*(samples[-1][0]-samples[0][0]) < .5:
        return
    if max(abs(base + slope*t - d) for t,d in samples) > .18:
        return
    return base, slope


def suggest(points, at, initial, previous=None):
    # An acceptance of a preview is not a new independent timing sample.
    fit = model(points)
    if fit:
        sample_times=[t for t,d in points if 0<t<86400 and abs(d)<=8]
        if min(sample_times)-30<=at<=max(sample_times)+30:
            estimate=round(10*(fit[0]+at*fit[1]))
            if abs(estimate)<=80 and 2<=abs(estimate-initial)<=50:
                return estimate,'בדיקת תיקון הדרגתי לפי הסימונים שלכם'
        return
    if type(previous) is int and abs(previous)<=80:
        if 2<=abs(previous-initial)<=50:
            return previous,'ניסיון עם התזמון שאישרתם במכשיר הזה'
        return


def track(enabled=True):
    query = dict(jsonrpc='2.0',id=1,method='Player.GetProperties',
                 params=dict(playerid=1,properties=['currentsubtitle','subtitles','subtitleenabled']))
    props = obj(xbmc.executeJSONRPC(json.dumps(query))).get('result',{})
    cur = props.get('currentsubtitle') or {}
    if (enabled and not props.get('subtitleenabled')) or cur.get('language') not in ('heb','he','iw') or cur.get('index',-1)<0:
        return
    if sum(1 for s in props.get('subtitles',[]) if s.get('language') in ('heb','he','iw'))!=1:
        return
    return digest(json.dumps(cur,sort_keys=True))


def pair_id(u, f, player):
    token = u.p('moransubs.current_sub_token')
    info = obj(u.p('subsync.delivered.'+token)) if token else {}
    cut = info.get('cut_signature','')
    if token:
        if (not isinstance(cut,str) or not re.fullmatch('cut1:[a-f0-9]{32}',cut) or info.get('selection_token')!=token
                or not u.p('moransubs.current_sub')
                or info.get('stream_hash')!=digest(player.getPlayingFile().strip())
                or info.get('selection_hash')!=digest(u.p('moransubs.current_sub'))
                or info.get('mode')!='global' or not str(info.get('key','')).endswith('|'+cut)):
            return
    else:
        return
    if f.stat().st_size>2500000:
        return
    return digest(('alignment-v1',cut,hashlib.sha256(f.read_bytes()).hexdigest()))


def current(player, u):
    if not player.isPlayingVideo() or not u.same() or u.child() or u.p('povil.tr.on'):
        return
    return (digest(player.getPlayingFile()),u.p('moransubs.current_sub_token'),digest(u.p('moransubs.current_sub')))


def delay(u):
    value=cue_shift(u.get('Player.SubtitleDelay'))
    return None if value is None else round(-value*10)


class Align(xbmcgui.WindowXMLDialog):
    def prepare(self,u,p,identity,selected,pair,lines,initial,source,signature):
        self.source=source
        self.signature=signature
        self.started=time.monotonic()
        self.u,self.player,self.identity,self.selected,self.pair=u,p,identity,selected,pair
        self.initial=self.applied=initial
        self.lines=lines
        self.t=p.getTime()
        self.paused=u.vis('Player.Paused')
        self.rewound=False
        self.index=0
        self.phase='browse'
        self.accepted=False
        self.closed=False
        self.busy=False
        self.previewing=False
        self.delivery = u.p('subsync.delivered.' + identity[1])
        self.record=u.store/'alignment32.json'
        if self.record.is_symlink() or self.record.resolve()!=u.root.resolve()/'addon_data'/u.skin/self.record.name:
            raise ValueError('Profile storage unavailable')
        raw=load(self.record,48000).get('pairs',{})
        self.pairs=raw if isinstance(raw,dict) else {}
        entry=self.pairs.get(pair,{})
        old=entry.get('points',[]) if isinstance(entry,dict) else []
        if not isinstance(old,list):old=[]
        self.points=[v for v in old if isinstance(v,list) and len(v)==2 and all(type(n) in (int,float) and math.isfinite(n) for n in v)][-12:] if isinstance(old,list) else []

        previous=entry.get('ticks') if isinstance(entry,dict) else None
        self.offer=suggest(self.points,lines[0][0],initial,previous) if lines else None

    def valid(self,restoring=False):
        try:
            stat=self.source.stat()
            return (not self.source.is_symlink() and (stat.st_mtime_ns,stat.st_size)==self.signature
                    and (restoring or self.u.p('subsync.delivered.' + self.identity[1]) == self.delivery)
                    and current(self.player,self.u)==self.identity and self.u.allowed() and track(not restoring)==self.selected)
        except (OSError,RuntimeError):
            return False

    def onInit(self):
        self.setFocusId(4411)
        self.paint()

    def paint(self):
        picking=self.phase=='browse'
        self.setProperty('browse','1' if picking else '')
        self.setProperty('mode',self.phase)
        self.setProperty('select',str(4 if self.index>len(self.lines) else self.index))
        if self.offer:
            ticks,label=self.offer
            self.setProperty('offer',label)
            self.setProperty('offerAmount',('הקדמה' if ticks>0 else 'איחור')+' %.1f'%(abs(ticks)/10) if ticks else 'ללא תיקון')
        self.setProperty('title',{'browse':'סנכרון לפי משפט','listen':'סמנו כשהדיבור מתחיל','check':'איך התזמון עכשיו?'}[self.phase])
        self.setProperty('detail',{'browse':'אפשר לאשר את התזמון או לבחור משפט ששמעתם','listen':'לחצו אישור ברגע שנשמעת המילה הראשונה','check':'ימינה להקדמה   ·   שמאלה לאיחור   ·   למעלה להשמעה חוזרת'}[self.phase])
        self.setProperty('action',{'browse':'אישור לבחירה','listen':'עכשיו','check':'אישור לשמירה'}[self.phase])
        self.setProperty('focusline',fit33(self.u.clean(self.lines[self.index-1][2]),3490,2) if 0<self.index<=len(self.lines) else '')
        self.setProperty('amount',('הקדמה' if self.applied>0 else 'איחור')+'  %.1f שנ׳'%(abs(self.applied)/10) if self.applied else 'ללא תיקון')
        self.setProperty('saved','אושר במכשיר' if self.pair in self.pairs else 'בדיקה מקומית')
        for i in range(1,4):
            line=self.lines[i-1] if i<=len(self.lines) else None
            self.setProperty('text'+str(i),fit33(self.u.clean(line[2]),3100) if line else '')
            self.setProperty('time'+str(i),stamp(line[0]) if line else '')

    def seek(self):
        self.rewound=True
        self.player.seekTime(max(0,self.lines[self.index-1][0]-self.applied/10-3.4))
        if self.u.vis('Player.Paused'):
            self.player.pause()
        self.started=time.monotonic()
        self.paint()

    def adjust(self,target,restoring=False):
        if abs(target)>80 or not self.valid(restoring) or delay(self.u)!=self.applied:
            return False
        for _ in range(24):
            if self.applied==target:
                return True
            if not self.valid(restoring):
                return False
            if self.applied != delay(self.u):
                return False
            step=1 if target>self.applied else -1
            count=min(5,abs(target-self.applied))
            for __ in range(count):
                self.u.call('Action(SubtitleDelayPlus)' if step>0 else 'Action(SubtitleDelayMinus)')
            prev=self.applied
            for __ in range(12):
                xbmc.sleep(20)
                v=delay(self.u)
                if v==prev+step*count:
                    break
            if v is None or not 0<(v-prev)*step<=count:
                return False
            self.applied=v
        return self.applied==target

    def finish(self):
        self.closed=True
        self.close()

    def commit(self):
        if not self.valid() or delay(self.u)!=self.applied:
            self.finish()
            return
        if self.index and not self.previewing:
            self.points.append([round(self.lines[self.index-1][0],2),self.applied/10])
        self.pairs.pop(self.pair,None)
        self.pairs[self.pair]=dict(ticks=self.applied,points=self.points[-12:])
        if self.record.is_symlink() or self.record.with_suffix('.tmp').is_symlink():
            self.finish()
            return
        self.accepted=bool(self.u.save(self.record,dict(pairs=dict(list(self.pairs.items())[-40:]))))
        self.finish()

    def onAction(self,a):
        if self.closed or self.busy:
            return
        self.busy=True
        try:
            k,touch=nav_key(self,a)
            if touch is not None:
                if self.phase=='browse':
                    k=vertical_key(k,touch)
                elif self.phase=='check' and k in (1,2):
                    k=3-k
                else:
                    return
            if k in (9,10,92,216,247):
                self.finish()
            elif k in (1,2,3,4,7):
                self.handle(k)
        except Exception:
            self.finish()
        finally:
            self.busy=False

    def handle(self,k):
        if not self.valid():
            self.finish()
            return
        if self.phase=='browse':
            if k in (3,4):
                self.index=(self.index+(1 if k==4 else -1))%(len(self.lines)+1+int(bool(self.offer)))
                self.paint()
            elif k==7:
                if self.index==0:
                    self.commit()
                elif self.index>len(self.lines) and self.offer:
                    self.previewing=True
                    self.index=1
                    self.phase='check'
                    if not self.adjust(self.offer[0]):
                        self.finish()
                        return
                    self.seek()
                else:
                    self.phase='listen'
                    self.seek()
        elif self.phase=='listen' and k==7 and time.monotonic()-self.started>.45:
            t=self.lines[self.index-1][0]
            distance=10*(t-self.player.getTime())
            # Keep the current value when a single press is within normal reaction jitter.
            # The viewer can still fine-tune it one tick at a time.
            target=self.applied if abs(distance-self.applied)<=2.0 else round(distance)
            if abs(target-self.initial)>50 or abs(target)>80:
                self.u.note('הסימון רחוק מהמשפט, נסו שוב')
                self.seek()
                return
            if not self.adjust(target):
                self.finish()
                return
            self.phase='check'
            self.seek()
        elif self.phase=='check':
            if k==7:
                self.commit()
            elif k==3:
                self.seek()
            elif k==4:
                self.previewing=False
                self.phase='listen'
                self.seek()
            elif k in (1,2):
                if not self.adjust(self.applied+(1 if k==2 else -1)):
                    self.finish()
                    return
                self.paint()

    def onClick(self,k):
        if getattr(self,'_drag44',None) and self._drag44.active:return
        if getattr(self,'_guard44',0)>0 and k not in (4550,4701,4499,4681):
            if __import__('time').monotonic()<self._guard44:return
        if k==4701:
            self.finish()
        elif k==4504 and self.offer and self.phase=='browse' and not self.busy and not self.closed:
            self.index=len(self.lines)+1
            self.handle(7)
        elif k==4702 or 4500<=k<=4500+len(self.lines):
            if self.phase=='browse' and k!=4702:self.index=k-4500
            if not self.busy and not self.closed:self.handle(7)

    def restore(self):
        if not self.valid(True):
            return
        if not self.accepted and self.applied!=self.initial:
            self.adjust(self.initial,True)
        if not self.rewound or current(self.player,self.u)!=self.identity:
            return
        self.player.seekTime(self.t)
        if self.paused!=self.u.vis('Player.Paused'):
            self.player.pause()


def open_panel(u):
    if u.p('subsync.align.ready') != '1' or u.p('studio.align33'):
        return
    if not u.allowed() or not u.vis('Player.SeekEnabled'):
        return
    if u.vis('Window.IsActive(videoosd)'):
        u.call('Dialog.Close(VideoOSD,true)')
        xbmc.sleep(150)
    p=xbmc.Player()
    identity=current(p,u)
    selected=track()
    f=u.subtitle(p) if identity and selected else None
    stat=f.stat() if f else None
    pair=pair_id(u,f,p) if f else None
    initial=delay(u)
    if not pair or initial is None or abs(initial)>80:
        u.note('צריך כתובית עברית פעילה עם זיהוי ודאי של הגרסה')
        return
    lines=[v for v in captions(f,p.getTime()+initial/10) if v[0]>4][-3:][::-1]
    dialog=Align('OnyxAlign32.xml',u.tr('special://skin/'),'Default','1080i')
    dialog.prepare(u,p,identity,selected,pair,lines,initial,f,(stat.st_mtime_ns,stat.st_size))
    if not dialog.valid():return
    try:
        u.setp('studio.align33','1')
        dialog.show()
        while not dialog.closed and not u.mon.waitForAbort(.25):
            if current(p,u)!=identity or not u.vis('Player.HasVideo'):
                break
            if not dialog.busy and (not dialog.valid() or u.p('subsync.align.ready') != '1'):
                break
            if dialog.phase=='listen' and time.monotonic()-dialog.started>12:
                break
    finally:
        try:
            dialog.close()
            dialog.restore()
        finally:
            u.home.clearProperty('studio.align33')
        if dialog.accepted:u.note('התזמון אושר במכשיר הזה')
        del dialog
