"""Onyx Home. On-demand board, retaining focus when a dialog closes."""
import datetime
import threading
import time
import xbmc
import xbmcgui
from studio_core21 import load,media_key,held_slot,fit33,availability
from rooms43 import MODES,RULES,FILTERS,STORE,key
import rooms43 as room
import evidence43 as he
import engine43
import expand43
from five_about import about

PAGESIZE=6
class Board(xbmcgui.WindowXMLDialog):
    def setup(self,u,mode=0,initial='',filters=None,candidates=None):
        self.u=u
        self.stop=threading.Event()
        self.lock=threading.RLock()
        self.mode=mode
        self.tab=mode
        self.zone=2
        self.reveal=''
        self.pos=self.base=0
        self.cmd=4
        self.last={}
        self.positions={}
        self.chosen_seasons={}
        self.undo_saved=None
        self.initial=initial
        self.cards,self.cache=room.snapshot(u)
        self.priority=room.priorities(candidates or [])
        self.state=load(u.store/STORE,96000)
        self.mix=[]
        self.temporary=filters is not None
        self.filters=filters if filters is not None else self.state.get('filters',[])
        if not isinstance(self.filters,list):self.filters=[]
        self.filters=[n for n in self.filters if type(n)==int and 0<=n<len(FILTERS)]
        for k in ('saved','mix'):
            if not isinstance(self.state.get(k),list):self.state[k]=[]
        if not isinstance(self.state.get('wait'),dict):self.state['wait']={}
        self.watch=self.state['wait']
        self.state['wait']=self.watch={k:v for k,v in self.watch.items() if isinstance(v,dict) and type(v.get('rule')) is int and 0<=v['rule']<len(RULES)}
        self.saved=self.state['saved']
        self.readyonly=self.favonly=False
        self.saved_filter=0
        self.sub=self.state.get('balance',1) if self.state.get('balance',1) in (0,1,2) else 1
        self.channel=0
        self.choice=None
        self.job=''
        self.status=''
        self.page=1
        self.player=None
        self.preview=None
        self.zapping=self.blind=self.running=False
        self.ticket=0
        self.revealed=False
        self.engine=engine43.preferred(u)
        self.options=engine43.available(u)
        self.eco=u.vis('Skin.HasSetting(Onyx2LowMotion)') or bool(u.p('studio.busy41'))
        self.nights=0
        self.measurements=None
        self.start()

    def start(self):
        self.index={key(d):d for d in self.cards}
        self.mix=[k for k in self.mix or ([] if getattr(self,'reset_mix',False) else self.state['mix']) if isinstance(k,str) and k in self.index][:2]
        for k,d in self.index.items():
            d['quality']=engine43.quality(self.u,d) if k in self.watch else 0
            w=self.watch.get(k,{})
            if w.get('rule') in (2,3) and w.get('s'):room.update(d,self.cache,w['s'])
            if self.mode==1 and k in self.chosen_seasons:
                room.update(d,self.cache,self.chosen_seasons[k])
        self.group(self.initial)
        if expand43.links(self.state) and self.active() and self.u.allowed():
            expand43.remember(self.u,self.state,self.index)
        if not self.temporary and self.state.get('lens'):self.sync_lens()

    def sync_lens(self):
        import lens43
        if not self.active() or not self.u.allowed():return
        if self.state.get('lens') and self.filters:
            if self.u.save(self.u.store/lens43.FILE,lens43.create(self.cards,self.filters)):
                if not self.u.vis('Skin.HasSetting(StudioLens43)'):self.u.call('Skin.SetBool(StudioLens43)')
        elif self.u.vis('Skin.HasSetting(StudioLens43)'):self.u.call('Skin.Reset(StudioLens43)')

    def onInit(self):
        self.setFocusId(4411)
        self.paint()
        if self.temporary and self.mode==0 and 0 in self.filters and not self.job:
            self.job_start('he')
        todo=getattr(self,'entry',None)
        if todo:
            self.entry=None
            self.zone=1
            self.cmd=4
            if todo=='find':
                todo=expand43.find(self)
                if not todo:self.close();return
            self.locate(todo)
            self.paint()

    def active(self):
        return not self.stop.is_set() and not self.u.mon.abortRequested() and self.u.same() and not self.u.child()

    def persist(self):
        if not self.active() or not self.u.allowed():return False
        if not expand43.remember(self.u,self.state,self.index):return False
        return self.u.save(self.u.store/STORE,self.state)

    def home_summary(self):
        if self.stop.is_set() or not self.u.allowed():return
        # Only counts in the current home session, never a title or a profile identifier.
        ready=sum(1 for d in self.cards if key(d) in self.watch and self.met(d))
        finished=sum(1 for d in self.cards if d['complete'])
        if self.watch:
            value='%d מתוך %d מוכנות'%(ready,len(self.watch))
            if len(self.watch)==1:value='בקשה אחת מוכנה' if ready else 'בקשה אחת בהמתנה'
        else:value='חפשו סרט או סדרה ובחרו למה לחכות'
        self.u.setp('studio.44.wait',value)
        self.u.setp('studio.44.binge',('עונה אחת מוכנה לבינג׳' if finished==1 else '%d עונות מוכנות לבינג׳'%finished) if finished else 'מצאו עונה שהסתיימה')

    def close(self):
        try:self.home_summary()
        except (AttributeError,RuntimeError,ValueError,KeyError,TypeError):pass
        self.stop.set()
        self.end_zap()
        super().close()

    def item(self):
        return self.items[self.pos] if self.items else None

    def met(self,d):
        w=self.watch.get(key(d))
        if not w:return False
        if w['rule'] in (2,3) and w.get('s') and d['s']!=w['s']:
            d=room.update(dict(d),self.cache,w['s'])
            if d['s']!=w['s']:return False
        return room.ready(d,w)

    def group(self,keep=''):
        m=self.mode
        self.suggesting=False
        a=list(self.cards)
        if m==0 and self.priority:
            a=[d for d in a if key(d) in self.priority]
        today=datetime.date.today()
        if m==0:
            a=[d for d in a if room.matches(d,self.filters,today) and (not self.favonly or key(d) in self.saved)]
            self.weekend=today.weekday() in (3,4,5) and not self.filters and not self.favonly
            a.sort(key=lambda d:(not self.met(d), key(d)not in self.saved,room.weekend(d) if self.weekend else 0))
            self.in_he=sum(bool(d['he'] or d.get('partial')) for d in a)
            self.rowname='סוף השבוע שלכם' if self.weekend else 'סרטים וסדרות מהבית'
        elif m==1:
            for item_key,season in self.chosen_seasons.items():
                if item_key in self.index:room.update(self.index[item_key],self.cache,season)
            a=[d for d in a if d['kind']=='tvshow' and d['s'] and room.matches(d,self.filters,today)]
            a.sort(key=lambda d:(not d['binge'],not d['complete'],-d['matched']))
        elif m==2:
            a=[d for d in a if key(d) in self.watch and (not self.readyonly or self.met(d))]
            for d in a:
                w=self.watch[key(d)]
                if w.get('rule') in (2,3) and w.get('s'):room.update(d,self.cache,w['s'])
            a.sort(key=lambda d:not self.met(d))
            if not self.watch:
                self.readyonly=False
                self.suggesting=True
                a=list(self.cards[:12])
        elif m==3:
            selected=[self.index[k] for k in self.saved if k in self.index]
            a=[d for d in selected if self.saved_filter==0 or
               self.saved_filter==1 and d['kind']=='movie' or
               self.saved_filter==2 and d['kind']=='tvshow' or
               self.saved_filter==3 and (d['he'] or d.get('partial'))]
        elif m==4:
            if len(self.mix)==2:
                a=room.blend(a,self.index[self.mix[0]],self.index[self.mix[1]],self.sub+1)
                a=[d for d in a if room.matches(d,self.filters,today)]
            else:a=[d for d in a if d['genres'] and key(d)not in self.mix]
        elif m==5:
            a=[d for d in a if d['trailer'] and (self.channel==0 or self.channel==1 and d['kind']=='movie' or self.channel==2 and d['kind']=='tvshow' or self.channel==3 and d['rank'])]
        elif m==6:
            a.sort(key=lambda d:not d['he'])
        if m in (0,1) and self.reveal in self.index:
            found=self.index[self.reveal]
            a=[found]+[d for d in a if key(d)!=self.reveal]
        self.items=a
        self.pos=next((i for i,d in enumerate(a) if key(d)==keep),0)
        self.base=max(0,self.pos-5)
        if (not self.items or self.suggesting) and self.zone==2:
            self.zone=1
            self.cmd=1 if m==2 and self.readyonly else 4

    def put(self,k,v):
        v=str(v) if v else ''
        if self.last.get(k)!=v:
            self.last[k]=v
            self.setProperty(k,v)

    def actions(self):
        if self.mode==0:return ('סינון הבית','בדיקת עברית','הכול' if self.favonly else 'השמורים שלי','לרשימה המלאה' if self.priority else 'עוד הצעות')
        if self.mode==1:return ('חלוקה לערבים' if not self.nights else 'תכנון וסינון','בדיקת עברית','בחירת עונה','עוד סדרות')
        if self.mode==2:return ('הוספת בקשה','כל הבקשות' if self.readyonly else 'רק מה שמוכן','בדיקה עכשיו','הסרת בקשה')
        if self.mode==3:return ('כל השמורים','סרטים','סדרות','עם עברית')
        if self.mode==4:return ('בחירה מחדש','העדפה בסגנון','סינון השילוב','שמירת השילוב')
        if self.mode==5:return ('להתחיל לזפזפ','בחירת ערוץ','בלי שמות' if not self.blind else 'עם שמות','השמורים שלי')
        return ('ניגון דרך '+self.engine,'החלפת תוסף','התאמה למכשיר','איפוס הלמידה')

    def paint(self):
        if not self.active():return
        p=self.put
        m,d=self.mode,self.item()
        p('back','חזרה')
        for i,label in enumerate(MODES):
            p('tab'+str(i),label)
            p('active'+str(i),int(m==i))
            p('hot'+str(i),int(self.zone==0 and self.tab==i))
        controls=self.controls()
        if not controls[self.cmd]:self.cmd=4
        for i,label in enumerate(controls):
            p('act'+str(i),label)
            p('cmd'+str(i),int(self.zone==1 and self.cmd==i))
        p('pos','%02d   /   %02d'%(self.pos+1,len(self.items)) if d else '')
        p('scene',(d.get('bg') or 'povil/studio/atrium15.jpg') if d else 'povil/studio/atrium15.jpg')
        p('pairA', self.index[self.mix[0]]['poster'] if m==4 and self.mix else '')
        p('pairB', self.index[self.mix[1]]['poster'] if m==4 and len(self.mix)>1 else '')
        p('meet','×' if m==4 and len(self.mix)>1 else '')
        row=['שמורים' if self.favonly else 'הבחירות שלכם' if self.filters else getattr(self,'rowname','סרטים וסדרות מהבית'),
             'עונות שהסתיימו תחילה','מוכנים לצפייה' if self.readyonly else 'הבקשות שלי',
             ['נשמרו לאחר כך','סרטים ששמרתם','סדרות ששמרתם','נמצאה עברית'][self.saved_filter],
             ['בחרו את הראשון','בחרו את השני','נבחרו לפי שתי הבחירות'][len(self.mix)],
             ['כל הטריילרים','סרטים','סדרות','נצפים בבילד'][self.channel],'בחירת סרט או סדרה'][m]
        if self.suggesting:row='הצעות למעקב   ·   בחרו כרזה להוספה' if d else 'הבקשה הראשונה שלכם'
        if m in (0,1) and self.reveal:row='מה שחיפשתם' if len(self.items)==1 else 'תוצאת החיפוש והצעות נוספות'
        p('row',row)
        note='לחיצה ארוכה לאפשרויות'
        if m==0 and self.filters:note='   ·   '.join(FILTERS[k]for k in self.filters)
        if m==0 and self.priority:note='המסך הקודם   ·   בדיקת עברית לעוד סרטים וסדרות'
        if m==3:note='השמירה במכשיר הזה   ·   לחיצה ארוכה לאפשרויות'
        if m==1:note='בדקו את העונה או את כל השורה'
        if m==2:note='המעקב יתחיל אחרי בחירה' if self.suggesting else 'לעריכה בחרו ניהול בקשות'
        if m==4:note='חפשו או בחרו כרזה' if len(self.mix)<2 else 'שמירת השילוב במכשיר הזה'
        if m==5:note='לחיצה על כרזה להפעלת טריילר'
        if m==6:note='אישור לפתיחה דרך '+self.engine
        if not d:note=''
        if m in (2,3):
            gap=sum(k not in self.index for k in (self.watch if m==2 else self.saved))
            if gap:note='חסרים פרטים   ·   '+('ניהול בקשות לשחזור' if m==2 else 'כל השמורים לשחזור')
        if d and not self.suggesting and m in (0,3):note='למטה או לחיצה ארוכה'
        if m==3 and self.undo_saved and not self.items and not self.job:
            note='לחצו למטה כדי להחזיר'
        p('more47','ביטול הסרה' if self.undo_saved and m==3 else 'אפשרויות' if d else '')
        p('small',fit33(self.job or self.status or note,1500 if d else 1930))
        hints=('','') if d else self.hints()
        p('empty',hints[0])
        p('empty2',hints[1])
        tag=MODES[m];meta=desc=metric=extra=''
        fraction=0
        heading=MODES[m]
        if not d:
            tag='התחילו בחיפוש לפי שם'
            desc=['בחרו סרט או סדרה','בדקו כמה פרקים שודרו וכמה מהם זמינים בעברית','חפשו סרט או סדרה ובחרו למה לחכות','שמרו סרט או סדרה כדי לחזור אליהם בקלות','בחרו שניים שאהבתם, ונמצא עוד כמוהם','בחרו טריילר ועברו לבאים אחריו','בחרו סרט או סדרה, ואז באיזה תוסף לפתוח'][m]
        if d:
            k=key(d)
            heading=fit33(d['title'],1830)
            rating='' if d['avg'] else 'TMDB  %.1f'%d['rating'] if d['rating'] else ''
            meta='   ·   '.join(x for x in [d['year'],' / '.join(d['genres'][:2]),rating,
                    '%d דקות'%round(d['duration']/60) if d['duration'] else ''] if x)
            tag='סדרה' if d['kind']=='tvshow' else 'סרט'
            if d['rank']:tag+='    /    מקום %d בבילד'%d['rank']
            if self.met(d):tag='הגיע הזמן   /   '+RULES[self.watch[k]['rule']]
            desc=d['note'] or d['plot']
            if m==0:
                count=self.in_he
                metric='%d עם עברית'%count
                extra='מתוך %d סרטים וסדרות   ·   כולל פרקים בודדים'%len(self.items)
                fraction=count/len(self.items)
            if m==1:
                tag='עונה %d   /   '%d['s']+('אפשר להתחיל בינג׳ בעברית' if d['binge'] else 'כל הפרקים שודרו' if d['complete'] else 'העונה עדיין מתעדכנת')
                desc='שודרו %d מתוך %d פרקים'%(d['aired'],d['count'])
                if d['ended']:desc+='   ·   הסדרה הסתיימה'
                if d['duration']:desc+='   ·   כ־%.1f שעות לעונה'%(d['duration']*d['count']/3600)
                metric='%d מתוך %d בעברית'%(d['matched'],d['count']) if d['matched'] else 'בדיקת עברית'
                missed=[j for j in range(1,d['count']+1) if (d['s'],j) not in self.cache['_episodes'].get(d['num'],set())]
                extra='נמצאה עברית לכל הפרקים' if d['binge'] else ('חסר מידע לפרקים  '+', '.join(map(str,missed)) if 0<len(missed)<=4 else 'בדיקה לפי פרק   ·   ייתכן שחסר מידע')
                fraction=d['matched']/d['count']
            if m==2 and self.suggesting:
                tag='חדר ההמתנה   /   הוספת בקשה ראשונה'
                heading='למה אתם מחכים?' if self.zone!=2 else heading
                if self.zone!=2:meta='בחרו סרט או סדרה ואז תנאי למעקב'
                desc='למשל, כתוביות בעברית לסרט או עונה שלמה שתורגמה'
                metric=extra=''
            elif m==2:
                tag='הבקשה מוכנה' if self.met(d) else 'עדיין בהמתנה'
                desc=RULES[self.watch[k]['rule']]
                total=sum(self.met(t)for t in self.items)
                metric='בקשה אחת מוכנה' if total==1 else '%d בקשות מוכנות'%total if total else 'טרם התקיים התנאי'
                if self.watch[k]['rule']==2 and d['count']:
                    metric='%d מתוך %d בעברית'%(d['matched'],d['count']) if d['matched'] else 'בדיקת עברית'
                    fraction=d['matched']/d['count']
                request=self.watch[k]
                if request['rule'] in (2,3) and request.get('s'):desc+='    ·    עונה %d'%request['s']
                if request['rule'] in (0,1) and d['kind']=='tvshow':desc+='    ·    פרק ראשון'
                extra='לפי המקור האחרון שנבחר' if request['rule'] in (5,6) else 'לפי הבדיקה האחרונה במכשיר'
                if self.watch[k]['rule']!=2:fraction=total/len(self.items)
            if m==3:
                metric='סרט או סדרה אחת' if len(self.items)==1 else '%d סרטים וסדרות'%len(self.items)
                extra='מתוך השמורים שנמצאו במכשיר'
                fraction=len(self.items)/max(1,len(self.saved))
            if m==4:
                tag='  ×  '.join(self.index[k]['title']for k in self.mix) or 'השילוב שלכם מתחיל כאן'
                desc='בחרו שתי יצירות ונחפש מה מחבר ביניהן' if len(self.mix)<2 else 'סוגות משותפות   ·   '+' / '.join(x for x in d['genres'] if any(x in self.index[k]['genres']for k in self.mix))
                metric='שילוב אישי';extra='העדפה לראשון' if self.sub==2 else 'העדפה לשני' if self.sub==0 else 'איזון בין שניהם'
                fraction=(self.sub+1)/4
            if m==5:
                tag='זפזופ   /   '+('תצוגה בהפתעה' if self.blind else 'טריילרים')
                desc='ימינה ושמאלה למעבר   ·   למטה לשמירה   ·   אישור לבחירה'
            if m==6:
                tag='ניגון חכם   /   '+self.engine
                desc='הדירוג משקלל איכות, גודל, פורמט וניסיון מקומי'
                if self.measurements is None:
                    trained=load(self.u.store/engine43.DEVICE,48000)
                    self.measurements=sum(v['n'] for v in trained.values() if isinstance(v,dict) and type(v.get('n'))==int and v['n']>0)
                count=self.measurements
                metric='למידה מקומית' if self.state.get('learn') else 'למידה כבויה'
                extra='%d דגימות במכשיר הזה'%count if count else 'אין עדיין מדידות ניגון'
                fraction=min(1,count/12)
        if not d and m==2 and self.readyonly:
            tag='סינון פעיל   /   רק מה שמוכן'
            desc='יש לכם בקשות שעדיין ממתינות'
        p('goldavg','ממוצע   %.1f'%d['avg'] if d and d['avg'] and not self.suggesting else '')
        rows=[]
        if m==1 and self.nights and d:
            import evenings44
            rows=evenings44.groups(d,self.cache,self.nights)
            if rows:
                p('itinerary','חלוקה ל־%d ערבים'%len(rows))
                for j,line in enumerate(evenings44.lines(rows)):
                    p('night'+str(j),line)
                    p('num44'+str(j),str(j+1))
                    p('hit'+str(j),int(rows[j][3]==rows[j][1]-rows[j][0]+1))
                desc+='   ·   '+metric
                p('small',self.job or self.status or 'הזמנים משוערים' if d['duration'] else self.job or self.status or 'לפי מספר הפרקים בעונה')
                metric=extra=''
            else:p('small',self.job or self.status or 'נדרשת עונה מלאה עם מספיק פרקים')
        if not rows:p('itinerary','')
        for j in range(len(rows),5):
            p('night'+str(j),'')
            p('hit'+str(j),0)
        p('tag',fit33(tag,2990))
        about(p,d,[self.items[k] for k in (self.pos+1,self.pos-1,self.pos+2) if 0<=k<len(self.items)],'' if d and heading==fit33(d['title'],1830) else heading)
        p('heading',heading)
        p('meta',fit33(meta,3680))
        p('desc',fit33(desc,3700))
        p('metric',metric if not (m==4 and self.mix) else '')
        p('metric2',fit33(extra,1950) if not (m==4 and self.mix) else '')
        dots=d['count'] if m==1 and d and d['count']<=12 else 12
        for j in range(12):
            lit=(d['s'],j+1) in self.cache['_episodes'].get(d['num'],set()) if m==1 and d and d['count']<=12 else j<round(12*fraction)
            shown=bool(metric) and j<dots and not (m==4 and self.mix)
            p('dot'+str(j),int(shown))
            p('bar'+str(j),int(lit and shown))
        if self.pos<self.base:self.base=self.pos
        if self.pos>=self.base+PAGESIZE:self.base=self.pos-PAGESIZE+1
        for j in range(PAGESIZE):
            z=self.items[self.base+j] if self.base+j<len(self.items)else None
            s=str(j)
            p('sel'+s,int(self.zone==2 and j+self.base==self.pos and z is not None))
            poster=z.get('poster','') if z else ''
            if z and m==1:
                poster=next((v['poster'] for v in z['seasons'] if v['s']==z['s'] and v['poster']),poster)
            p('under'+s,z.get('poster','') if z and poster!=z.get('poster') else '')
            p('poster'+s,poster)
            p('place'+s,'')
            p('count'+s,('%d עם עברית'%z['matched'] if z['matched'] else 'לבדיקה') if z and m==1 else '')
            p('icon'+s,'povil/studio/'+('favfilm' if z and z['kind']=='movie' else 'favshow')+'.png' if z else '')
            title=z['title'] if z else ''
            label=fit33(title,930,2)
            if '\n' in label and len(label.rsplit('\n',1)[1])<=2 and ' ' not in title:
                label=fit33(title,1060)
            p('label'+s,label)
            badge=''
            if z:
                badge='מקום %d בבילד'%z['rank'] if z['rank'] else 'סדרה' if z['kind']=='tvshow' else 'סרט'
                if z['he']:badge='עברית לפרק 1' if z['kind']=='tvshow' else 'יש עברית'
                elif z.get('partial'):badge='יש פרקים בעברית'
                if m==1:badge='עונה %d  ·  %d/%d'%(z['s'],z['aired'],z['count'])
                elif m==2 and self.suggesting:badge='סדרה' if z['kind']=='tvshow' else 'סרט'
                elif m==2:badge='מוכן' if self.met(z) else 'ממתין'
                elif key(z) in self.saved:badge='שמרתי'
            p('badge'+s,badge)


    def job_start(self,what,single=False,visible=False):
        if self.job:return
        d=self.item()
        if what=='he' and not d and self.mode!=0:return
        if self.mode==2 and d:
            request=self.watch.get(key(d),{})
            if request.get('rule') in (2,3) and request.get('s'):
                d=room.update(dict(d),self.cache,request['s'])
                if request['s']!=d['s']:
                    self.status='אין מידע לעונה המבוקשת'
                    self.paint();return
        self.job='בודקים עברית…' if what=='he' else 'מעדכנים…'
        if what=='stored':self.job='בודקים במכשיר…'
        self.status=''
        self.paint()
        mode=self.mode
        valid=lambda:self.active() and self.u.allowed() and not self.zapping and self.mode==mode
        items=self.items[self.pos:]+self.items[:self.pos] if self.items else []
        tasks=[]
        missing=[]
        if what=='he':
            if mode==1 and visible:
                group=self.items[self.base:self.base+PAGESIZE]
                for row in [d]+[x for x in group if x is not d]:
                    if row['matched']>=row['count']:continue
                    tasks.append((row['num'],row['imdb'],row['s'],1))
            elif mode==1 or (mode==2 and not self.suggesting and self.watch[key(d)]['rule']==2):
                for i in range(1,d['count']+1):
                    if not availability(self.cache,d['num'],d['s'],i):tasks.append((d['num'],d['imdb'],d['s'],i))
            else:
                if mode==0 and self.priority and not single:
                    missing=[v for k,v in self.priority.items() if k not in self.index or not self.index[k].get('imdb')]
                    entries=[self.index[k] for k in self.priority if k in self.index]
                elif single or mode==2:entries=[d] if d else []
                elif mode==0:
                    # Start at the selected card, even if the list was filtered.
                    shown={key(x) for x in items}
                    entries=items+[x for x in self.cards if key(x) not in shown]
                else:entries=items
                for x in entries:
                    j=int(x['kind']=='tvshow')
                    if not x['he'] and not (mode!=2 and x.get('partial')):tasks.append((x['num'],x.get('imdb',''),j,j))
        def work():
            status='הבדיקה הסתיימה'
            result=[]
            try:
                if what=='he':
                    def sent(k,ok,n,h,end):
                        result[:]=[n,h]
                        if not end and valid():
                            self.job='%d בקשות   ·   %d התאמות'%(n,h)
                            self.put('small',self.job)
                    if missing and valid():
                        # Only on the explicit check button. One provider request per missing ID, at most four.
                        batch=missing[:4]
                        try:
                            expanded=expand43.expand(self.u,batch,valid,batch[0]['kind'])
                            for x in reversed(batch):
                                item=expanded.get(key(x),{})
                                if item.get('imdb'):
                                    j=int(x['kind']=='tvshow')
                                    tasks.insert(0,(x['num'],item['imdb'],j,j))
                        except Exception:pass
                    outcome=he.verify(self.u,tasks,valid,sent,series=mode not in (1,2),seasons=visible)
                    status=he.status(outcome) or ('נוספו %d התאמות לעברית'%result[1] if result else 'הבדיקה הסתיימה')
                elif what=='stored':
                    status='נבדק המידע השמור במכשיר'
                else:
                    source=[d] if what=='refresh' else []
                    updated=expand43.expand(self.u,source,valid,d['kind'] if source else what,self.page,force=bool(source))
                    if valid() and not source and updated:self.page=self.page%20+1
                    status='אין מידע חדש' if not updated or (source and key(d) not in updated) else 'הכול מעודכן'
                if not valid():return
                cards,cache=room.snapshot(self.u)
                with self.lock:
                    if not valid():return
                    keep=key(self.item()) if self.item() else ''
                    self.cards,self.cache=cards,cache
                    self.initial=keep
                    self.start()
            except Exception as exc:
                xbmc.log('Onyx board refresh '+type(exc).__name__,xbmc.LOGWARNING)
                status='הבדיקה לא הסתיימה   ·   נסו שוב מאוחר יותר'
            finally:
                with self.lock:
                    self.job=''
                    if valid():self.status=status;self.paint()
        threading.Thread(target=work,daemon=True).start()

    def switch(self,i):
        current=self.item()
        if current and not self.suggesting:self.positions[self.mode]=key(current)
        if i==6:self.measurements=None
        self.mode=self.tab=i
        self.reveal=''
        if i==2:self.readyonly=False
        self.zone=2
        self.status=''
        self.cmd=4
        if i==3:self.saved_filter=0
        self.group(self.positions.get(i,''))
        self.paint()

    def dialog(self,title,options):
        if not options:return -1
        j=xbmcgui.Dialog().select(title,options,useDetails=not isinstance(options[0],str))
        if not self.active() or not self.u.allowed():return -1
        self.setFocusId(4411)
        if not 0<=j<len(options):return -1
        return j

    def pin(self,d):
        k=key(d)
        if k in self.saved:self.saved.remove(k);self.status='לחצו למטה כדי להחזיר' if self.mode==3 else 'הוסר מהשמורים';self.undo_saved=d
        elif len(self.saved)<50:self.saved.insert(0,k);self.status='נשמר לאחר כך';self.undo_saved=None
        else:self.status='הרשימה מלאה, יש בה מקום ל־50'
        if not self.persist():
            self.undo_saved=None
            if k in self.saved:self.saved.remove(k)
            else:self.saved.insert(0,k)
            self.status='השמירה לא הצליחה'


    def options47(self):
        if self.undo_saved and self.mode==3:
            d=self.undo_saved
            k=key(d)
            if k not in self.saved:self.pin(d)
            if k in self.saved:
                self.undo_saved=None
                self.saved_filter=0
                self.zone=2
                self.group(k)
            self.paint()
        elif self.item():
            self.zone=2
            self.paint()
            self.item_options()

    def controls(self):
        labels=list(self.actions())
        m=self.mode
        d=self.item()
        if m==2:
            missing=any(k not in self.index for k in self.watch)
            labels=['בחירה מהרשימה' if self.cards else '',
                    ('כל הבקשות' if self.readyonly else 'רק מה שמוכן') if self.watch else '',
                    'בדיקה עכשיו' if d and not self.suggesting else '',
                    'ניהול בקשות' if missing or self.watch else '']
        if m==3 and not self.saved:labels=['']*4
        if m==0 and self.reveal and d and self.reveal==key(d):labels[1]='בדיקה'
        if m==2 and not labels[2] and labels[3]:
            labels[2],labels[3]='ניהול בקשות',''
        if m==4 and len(self.mix)<2:labels=['בחירה מחדש' if self.mix else '','','','']
        if not d:
            if m==0:labels[1]=''
            if m==1:labels[1]=labels[2]=''
            if m==5:labels[0]=labels[2]=''
            if m==6:labels[0]=''
        labels.append(('חיפוש לפי שם','חיפוש סדרה','חיפוש למעקב','חיפוש ושמירה','חיפוש לשילוב','חיפוש טריילר','חיפוש לניגון')[m])
        return labels

    def hints(self):
        m=self.mode
        if m==2:
            if self.readyonly:return ('אין כרגע בקשה מוכנה','בחרו ״כל הבקשות״ כדי לראות גם את מה שבדרך')
            if self.watch:return ('חסרים פרטים על הבקשות','בחרו ״ניהול בקשות״ כדי להחזיר אותם')
            return ('כאן יופיעו הבקשות שלכם','בחרו ״חיפוש למעקב״ ואז בחרו למה לחכות')
        if m==3:
            if self.saved_filter:return ('אין שמורים בסינון הזה','בחרו ״כל השמורים״ או חפשו משהו חדש')
            if self.saved:return ('חסרים פרטים','בחרו ״כל השמורים״ כדי להחזיר אותם')
            return ('עדיין לא שמרתם כלום','בחרו ״חיפוש ושמירה״ או לחצו ארוכות על כרזה במסך אחר')
        return {0:('לא מצאנו משהו מתאים','חפשו לפי שם או שנו את סינון הבית'),
                1:('אין עונה שמתאימה כרגע','חפשו סדרה לפי שם או בחרו ״עוד סדרות״'),
                4:('אין התאמה לשילוב הזה' if len(self.mix)==2 else 'מה תרצו לשלב?','חפשו עוד אחד כדי ליצור שילוב חדש'),
                5:('אין טריילרים בערוץ','חפשו שם של סרט או סדרה או החליפו ערוץ'),
                6:('מה תרצו להפעיל?','חפשו לפי שם ובחרו את תוסף הניגון')}[m]

    def locate(self,row):
        if not row or not self.active():return
        d=expand43.resolve(self,row)
        if not d:return
        m,k=self.mode,key(d)
        if m==2:
            self.wait_for(d)
            return
        if m==1:
            if not d['s']:self.status='לא נמצאו עונות ששודרו';return
            if len(d['seasons'])>1 and not self.season(d):return
        if m==3:
            if k not in self.saved:self.pin(d)
            else:self.status='כבר שמור אצלכם'
            if k not in self.saved:return
            self.saved_filter=0
        if m==4:
            if not d['genres']:self.status='חסר מידע על הסוגה';return
            if len(self.mix)==2:
                j=self.dialog('מה להחליף?',[self.index[n]['title'] for n in self.mix]+['התחלה מחדש'])
                if j<0:return
                if j==2:self.mix=[k]
                elif self.mix[1-j]==k:self.status='בחרו שניים שונים';return
                else:self.mix[j]=k
            elif k in self.mix:self.status='השני צריך להיות אחר';return
            else:self.mix.append(k)
            self.status='בחרו את השני' if len(self.mix)==1 else 'השילוב עודכן'
        if m==5:
            if not d['trailer']:self.status='אין לזה טריילר';return
            self.channel=0
        if m in (0,1):self.reveal=k
        self.zone=2
        self.group(k)
        if m==4 and len(self.mix)==1:self.zone=1;self.cmd=4

    def season(self,d):
        choices=list(reversed(d['seasons']))
        j=self.dialog('בחירת עונה   ·   '+d['title'],['עונה %d   ·   %d פרקים'%(s['s'],s['n']) for s in choices])
        if j<0:return False
        room.update(d,self.cache,choices[j]['s'])
        return True

    def repair(self,keys):
        todo=[dict(zip(('kind','num'),k.split(':'))) for k in keys if k not in self.index and k in expand43.links(self.state)][:6]
        if not todo:self.status='הכול זמין';return
        def recover(valid):
            for kind in ('movie','tvshow'):
                items=[d for d in todo if d['kind']==kind]
                if items and valid():expand43.expand(self.u,items,valid,kind)
            return True
        if expand43.fetch(self,'מחזירים את הפרטים',recover):
            self.cards,self.cache=room.snapshot(self.u)
            self.initial=''
            self.start()
            restored=sum(key(d) in self.index for d in todo)
            self.status='הפרטים חזרו' if restored==len(todo)==1 else 'חזרו הפרטים של %d מתוך %d'%(restored,len(todo))

    def manage(self):
        d=self.item()
        missing=[k for k in self.watch if k not in self.index]
        ops=['להחזיר פרטים חסרים'] if missing else []
        if d:ops+=['שינוי תנאי המעקב','הסרה מחדר ההמתנה']
        if self.readyonly and not d:ops+=['הצגת כל הבקשות']
        j=self.dialog(d['title'] if d else 'ניהול בקשות',ops)
        if j<0:return
        if missing and j==0:self.repair(missing);return
        if not d:self.readyonly=False;self.group();return
        if j==len(ops)-2:self.wait_for(d);return
        if xbmcgui.Dialog().yesno('חדר ההמתנה','להסיר את הבקשה עבור '+d['title']+'?'):
            k=key(d)
            old=self.watch.pop(k)
            if not self.persist():self.watch[k]=old;self.status='השמירה לא הצליחה';return
            self.readyonly=False
            self.status='הבקשה הוסרה'
            self.group()

    def wait_for(self,d):
        k=key(d)
        if len(self.watch)>=50 and k not in self.watch:self.status='יש מקום ל־50 בקשות';return
        d=dict(d)
        d['quality']=engine43.quality(self.u,d)
        ids=([0,1,2,3,4] if d['s'] else [0,1,4]) if d['kind']=='tvshow' else [0,1,5,7]+([6] if d['quality'] else [])
        j=self.dialog('למה לחכות?   ·   '+d['title'],[RULES[i]+('   ·   בחירת עונה' if i in (2,3) and len(d['seasons'])>1 else '   ·   פרק ראשון' if i in (0,1) and d['kind']=='tvshow' else '') for i in ids])
        if j<0:return
        if ids[j] in (2,3) and len(d['seasons'])>1 and not self.season(d):return
        old=self.watch.get(k)
        self.watch[k]=room.rule(d,ids[j])
        if not self.persist():
            if old:self.watch[k]=old
            else:self.watch.pop(k,None)
            self.status='השמירה לא הצליחה'
            return
        self.status='הבקשה עודכנה' if old else 'נוסף לחדר ההמתנה'
        if self.mode==2:
            self.index[k].update(d)
            self.readyonly=False
            self.zone=2
            self.group(k)


    def hold(self,action):
        if self.zapping:return
        if action.getId()==117 and self.mode==3 and self.undo_saved and not self.items:self.options47();return
        if not self.items:return
        j=held_slot(self,action,4600,PAGESIZE,self.pos-self.base if self.zone==2 else -1)
        if not 0<=j<min(PAGESIZE,len(self.items)-self.base):return
        self.pos=self.base+j
        self.zone=2
        self.paint()
        self.item_options()

    def item_options(self):
        d=self.item()
        if not d:return
        k=key(d)
        labels=['שינוי תנאי המעקב' if k in self.watch else 'מעקב בחדר ההמתנה','הסרה מהשמורים' if k in self.saved else 'שמירה לאחר כך','שילוב עם עוד אחד','בדיקת עברית']+['פתיחה דרך '+x for x in self.options]
        if 'POV' in self.options:labels.append('מועדפי POV')
        j=self.dialog(d['title'],labels)
        if j==0:self.wait_for(d)
        if j==1:
            self.pin(d)
            if self.mode==3 or (self.mode==0 and self.favonly):
                before=self.pos
                self.group()
                self.pos=min(before,max(0,len(self.items)-1))
                self.base=max(0,self.pos-PAGESIZE+1)
        if j==2:
            self.mix=[k]
            self.sub=1
            self.switch(4);return
        if j==3:self.job_start('he',single=True)
        if j==4+len(self.options):
            from studio_core21 import favorite_action
            favorite_action(self.u,d)
        elif j>=4:self.engine=self.options[j-4];self.pick(d);return
        self.paint()

    def pick(self,d):
        if self.active() and self.u.allowed():
            self.choice=(d,self.engine)
            self.close()

    def command(self,i):
        d=self.item()
        m=self.mode
        self.status=''
        if i==4:
            if self.job:self.status='ממתינים לסיום הבדיקה';self.paint();return
            try:self.locate(expand43.find(self))
            finally:
                if self.active():self.setFocusId(4411);self.paint()
            return
        if (m==0 and i in (2,3)):self.reveal=''
        if i==0 and m==1:
            opts=[2,3,4,5]
            selected=self.dialog('תכנון בינג׳',['חלוקה ל־%d ערבים'%n for n in opts]+['תצוגת עברית לפי פרק','סינון עונות'])
            if selected<0:return
            if selected<=4:
                self.nights=opts[selected] if selected<4 else 0
                self.zone=2 if d else 1
                self.paint();return
        if i==0 and m in (0,1) or m==4 and i==2:
            r=xbmcgui.Dialog().multiselect('הסינון שלי   ·   שמירה במכשיר',list(FILTERS),preselect=list(self.filters))
            if r is None or not self.active():return
            self.reveal=''
            self.filters=sorted(set(r))
            self.state['filters']=self.filters
            if self.filters:
                self.state['lens']=xbmcgui.Dialog().yesno('סינון הבית','להפעיל את הסינון גם בשורות הסרטים והסדרות במסך הבית? הוא מתעדכן כשפותחים את הבית שלי.')
            else:self.state['lens']=False
            self.persist()
            self.sync_lens()
        elif m==0:
            if i==1:self.job_start('he',single=bool(self.reveal and d and self.reveal==key(d)));return
            if i==2:self.favonly=not self.favonly
            if i==3:
                if self.priority:
                    self.priority={}
                    self.group();self.paint();return
                q=self.dialog('עוד הצעות',['סרטים','סדרות'])
                if q>=0:self.job_start(('movie','tvshow')[q])
                return
        elif m==1:
            if i==1:
                if not d or self.job:return
                check=self.dialog('בדיקת כתוביות בעברית',[
                    'עונה %d של %s'%(d['s'],d['title']),'כל העונות המוצגות בשורה'])
                if check>=0:self.job_start('he',visible=check==1)
                return
            if i==2 and d:
                seasons=list(reversed(d['seasons']))
                j=self.dialog('בחירת עונה',['עונה %d   ·   %d פרקים'%(s['s'],s['n'])for s in seasons])
                if j>=0:
                    self.chosen_seasons[key(d)]=seasons[j]['s']
                    room.update(d,self.cache,seasons[j]['s'])
                    self.group(key(d));self.zone=2;self.paint()
                return
            if i==3:self.job_start('tvshow');return
        elif m==2:
            if i==0:
                j=self.dialog('אחרי מה לעקוב?',[expand43.label(x) for x in self.cards])
                if j>=0:self.wait_for(self.cards[j])
                self.paint();return
            if i==1:self.readyonly=not self.readyonly
            if i==2 and d and not self.suggesting:
                rule=self.watch[key(d)]['rule']
                self.job_start('refresh' if rule in (3,4) else 'stored' if rule in (1,5,6,7) else 'he',single=True);return
            if i==3 or (i==2 and not d):self.manage();self.paint();return
        elif m==3:
            self.saved_filter=i
            if i==0 and any(k not in self.index for k in self.saved):
                if xbmcgui.Dialog().yesno('שמורים','להחזיר פרטים חסרים?'):self.repair(self.saved)
        elif m==4:
            if i==0:
                self.mix=[];self.sub=1
                self.status='בחרו שניים לשילוב חדש'
                self.reset_mix=True
            if i==1:
                q=self.dialog('מה יוביל את השילוב?',['יותר כמו השני','איזון בין שניהם','יותר כמו הראשון'])
                if q>=0:self.sub=q
            if i==3:
                if len(self.mix)!=2:self.status='בחרו שניים'
                else:
                    self.state.update(mix=self.mix[:],balance=self.sub)
                    self.status='השילוב נשמר' if self.persist() else 'השמירה לא הצליחה'
        elif m==5:
            if i==0 and d:self.start_zap();return
            if i==1:
                j=self.dialog('בחירת ערוץ',['הכול','סרטים','סדרות','נצפים בבילד'])
                if j>=0:self.channel=j
            if i==2:self.blind=not self.blind;self.paint();return
            if i==3:self.switch(3);return
        elif m==6:
            if i==0 and d:self.pick(d);return
            if i==1:
                j=self.dialog('תוסף מועדף למסך הזה',self.options)
                if j>=0:self.engine=self.options[j]
            if i==2:
                current=self.state.get('learn')
                ok=not current and xbmcgui.Dialog().yesno('התאמה למכשיר','לשמור במכשיר בלבד נתוני ביצועים לפי פורמט? שמות של סרטים וכתובות לא נשמרים.')
                self.state['learn']=bool(ok)
                if self.persist():self.u.call('Skin.SetBool(StudioLearn43)' if ok else 'Skin.Reset(StudioLearn43)')
            if i==3 and xbmcgui.Dialog().yesno('התאמה למכשיר','לאפס את מדידות הביצועים?'):
                if self.u.save(self.u.store/engine43.DEVICE,{}):self.measurements=0
            self.paint();return
        self.zone=2
        self.group()
        self.paint()
        if m==0 and i==0 and 0 in self.filters:self.job_start('he')

    def enter(self):
        if self.zone==0:self.switch(self.tab);return
        if self.zone==1:self.command(self.cmd);return
        d=self.item()
        if not d:return
        if self.suggesting:self.wait_for(d);self.paint();return
        if self.mode==4 and len(self.mix)<2:
            self.mix.append(key(d));self.group();self.paint();return
        if self.mode==5:self.start_zap();return
        self.pick(d)

    def stop_preview(self):
        self.ticket+=1
        if getattr(self,'request43','') and self.u.p('povil.tr.ask')==self.request43:
            self.u.home.clearProperty('povil.tr.ask')
            self.u.call('NotifyAll(povil.trailer,stop)')
        self.request43=''
        if self.player:
            try:
                if self.player.isPlayingVideo() and self.player.getVideoInfoTag().getTitle()==self.preview:
                    self.player.stop()
            except RuntimeError:pass
        self.player=None
        self.put('running',0)

    def end_zap(self):
        if self.zapping and self.u.same():self.u.home.clearProperty('studio.zap43')
        self.zapping=False
        self.stop_preview()
        if not self.stop.is_set():self.put('zapping',0)

    def start_zap(self):
        if self.u.vis('Skin.HasSetting(POVILNoTrailers)'):
            self.status='טריילרים כבויים בהגדרות';self.paint();return
        self.stop_preview()
        self.zapping=True
        self.u.setp('studio.zap43','1')
        self.revealed=not self.blind
        ticket=self.ticket
        d=self.item()
        self.put('zapping',1)
        self.put('zapbg','' if self.blind else d.get('bg'))
        self.put('zapname','מה מתנגן?' if self.blind else d['title'])
        self.put('zapsub','מכינים את הטריילר…')
        self.put('zapindex','%d    /    %d'%(self.pos+1,len(self.items)))
        self.put('zaphint','למעלה לערוץ   ·   למטה לשמירה   ·   אישור לבחירה')
        def current():return self.active() and self.zapping and self.ticket==ticket
        def run():
            if self.stop.wait(.85 if self.eco else .48) or not current() or not self.u.allowed():return
            if self.u.vis('Player.HasVideo') and not self.u.p('povil.tr.on'):
                self.put('zapsub','כבר מתנגן וידאו');return
            trailer='plugin://plugin.video.youtube/play/?video_id='+d['trailer']
            if not self.u.vis('System.AddonIsEnabled(plugin.video.youtube)'):
                self.put('zapsub','נדרש תוסף YouTube להצגת טריילרים');return
            with self.lock:
                if not current() or not self.u.allowed():return
                self.request43=trailer
                self.u.setp('studio.zap43',trailer)
                self.u.setp('povil.tr.ask',trailer)
                self.u.call('NotifyAll(povil.trailer,ask)')
            since=time.monotonic()
            started=0
            while current():
                if self.u.p('povil.tr.on')==trailer and self.u.vis('Player.HasVideo'):
                    if not started:
                        started=time.monotonic()
                        self.put('running',1)
                        self.put('zapsub','אישור לחשיפה' if self.blind else '   ·   '.join(d['genres'][:3]))
                    if self.blind and time.monotonic()-started>=6 and not self.revealed:
                        self.revealed=True
                        self.put('zapname',d['title'])
                        self.put('zapsub','אישור לבחירה')
                elif started or time.monotonic()-since>15:
                    with self.lock:
                        if not current():return
                        self.stop_preview()
                        self.put('zapsub','לטריילר הבא לחצו שמאלה' if started else 'הטריילר אינו זמין כרגע')
                    return
                self.stop.wait(.2)
            return
        threading.Thread(target=run,daemon=True).start()

    def onAction(self,a):
        with self.lock:
            if not self.active():self.close();return
            k,y=media_key(self,a)
            if self.zapping:
                if k in (9,10,92,216):self.end_zap();self.paint()
                elif k in (1,2):
                    self.pos=(self.pos+(1 if k==1 else -1))%len(self.items);self.start_zap()
                elif k==4:self.pin(self.item());self.put('zapsub',self.status)
                elif k==3:self.end_zap();self.command(1)
                elif k==7:self.zap_pick()
                return
            if k in (9,10,92,216):self.close();return
            if k==11:self.options47();return
            if k==7:self.enter();return
            if k==4 and y is None and (self.zone==2 or (
                    self.zone==1 and self.mode==3 and self.undo_saved and not self.items)):
                self.options47();return
            if k in (3,4):self.zone=min(2 if self.items else 1,max(0,self.zone+(1 if k==4 else -1)))
            elif k in (1,2,5,6):
                if y is not None and y>=0:self.zone=0 if y<135 else 1 if y<560 else 2 if self.items else 1
                v={1:1,2:-1,5:-6,6:6}[k]
                if self.zone==0:self.tab=(self.tab+v)%len(MODES)
                elif self.zone==1:
                    order=[i for i in (4,0,1,2,3) if self.controls()[i]]
                    self.cmd=order[(order.index(self.cmd)+v)%len(order)] if self.cmd in order else 4
                elif self.items:self.pos=max(0,min(len(self.items)-1,self.pos+v))
            else:return
            self.paint()

    def zap_pick(self):
        if not self.revealed:
            self.revealed=True;self.put('zapname',self.item()['title']);self.put('zapsub','אישור לבחירה')
        else:self.pick(self.item())

    def onClick(self,k):
        if getattr(self,'_drag44',None) and self._drag44.active:return
        if getattr(self,'_guard44',0)>0 and k not in (4550,4701,4499,4681):
            if __import__('time').monotonic()<self._guard44:return
        with self.lock:
            if not self.active():self.close();return
            if self.zapping:
                if k==4681:self.end_zap();self.paint()
                elif k==4680:self.zap_pick()
                return
            if k==4978:
                self.options47()
                if self.active():self.setFocusId(4411)
                return
            if k==4550:self.close();return
            if 4500<=k<=4506:self.switch(k-4500)
            elif 4520<=k<4525 and self.controls()[k-4520]:self.zone=1;self.cmd=k-4520;self.command(self.cmd)
            elif 4600<=k<4606 and self.base+k-4600<len(self.items):
                self.pos=self.base+k-4600;self.zone=2;self.enter()
            if self.active():self.setFocusId(4411)

def shortcut(u,item=None):
    if not u.allowed():return
    titles=['הצגה בבית שלי','בחירת עונה לבינג׳','חדר ההמתנה   ·   מעקב ולוח סדרות','הוספה לשמורים','שילוב עם עוד אחד','חיפוש טריילר','פתיחה בניגון חכם']
    if item:
        kind='tvshow' if item.get('series') else item.get('kind')
        row=dict(kind=kind,num=str(item.get('num','')))
        if not room.priorities([row]):return
        choices=[2,3,4]+([1] if kind=='tvshow' else [])+[5,6]
        heading=item.get('series') or item.get('title') or 'הוספה'
    else:
        choices=[2,3,1,4,5,6,0]
        heading='חיפוש לפי שם   ·   לאן להוסיף?'
    j=xbmcgui.Dialog().select(heading,[titles[i] for i in choices])
    if 0<=j<len(choices) and u.allowed():show(u,choices[j],entry=row if item else 'find')

def show(u,mode=0,initial='',filters=None,candidates=None,entry=None):
    if not u.allowed():return
    win=Board('OnyxBoard43.xml',u.tr('special://skin/'),'Default','1080i')
    win.setup(u,mode,initial,filters,candidates)
    win.entry=entry
    win.doModal()
    act=win.choice
    del win
    if act and u.allowed():engine43.launch(u,*act)
