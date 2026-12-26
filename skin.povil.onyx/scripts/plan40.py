"""On-demand personal TV schedule. Navigation never queries the providers."""
import xbmcaddon
import xbmcgui

import lineup40 as calendar
import shelf21
from studio_core21 import fit33, media_key
from five_about import about

DAYS = ('שני', 'שלישי', 'רביעי', 'חמישי', 'שישי', 'שבת', 'ראשון')
MODES = ('שבעת הימים הבאים', 'שבעת הימים שעברו', 'כל הסדרות')
PAGE = 4


def connected():
    try:
        pov = xbmcaddon.Addon('plugin.video.pov')
        return tuple(key for key, setting in (('trakt', 'trakt_user'), ('mdbl', 'mdblist_user'))
                     if pov.getSetting(setting).strip())
    except (RuntimeError, TypeError):
        return ()


def relative(day, today):
    return {-1: 'אתמול', 0: 'היום', 1: 'מחר'}.get((day-today).days, DAYS[day.weekday()])


def count(n):
    return 'פרק אחד' if n == 1 else '%s פרקים' % n


def details(item):
    if 'episode' in item:
        return 'עונה %s   ·   פרק %s' % (item['season'], item['episode'])
    return '   ·   '.join(calendar.NAMES[k] for k in item['origin'])


class Planner(xbmcgui.WindowXMLDialog):
    def setup(self, u, data):
        self.u, self.data, self.today = u, data, data['today']
        self.choice = None
        self.last = {}
        self.private = u.vis('Skin.HasSetting(StudioPrivacy)')
        self.eco = u.p('studio.eco') == '1'
        self.mode = self.day = self.pos = 0
        self.focus = 'list'
        self.group()

    def group(self):
        start = self.today - (7 if self.mode == 1 else 0)*calendar.DAY
        self.days = [start+n*calendar.DAY for n in range(7)]
        self.week = [d for d in self.data['events'] if d['day'] in self.days]
        if self.mode == 1:
            self.week.sort(key=lambda d: d['day'], reverse=True)
            self.days.reverse()
        self.upcoming = {}
        if self.mode == 2:
            for event in self.week:
                self.upcoming.setdefault(event['num'], event)
        self.pos = 0
        self.items = (self.data['shows'] if self.mode == 2 else
                      [d for d in self.week if not self.day or d['day'] == self.days[self.day-1]])
        if not self.items and self.focus == 'list':
            self.focus = 'mode' if self.mode == 2 or not self.week else 'days'

    def onInit(self):
        self.last.clear()
        self.setFocusId(4411)
        self.paint()

    def put(self, name, value):
        if value != self.last.get(name):
            self.setProperty(name, value)
            self.last[name] = value

    def paint(self):
        put = self.put
        all_series = self.mode == 2
        cur = self.items[self.pos] if self.items else {}
        put('allShows', '1' if all_series else '')
        put('hint', ('ימינה ושמאלה לבחירת תקופה    ·    למטה להמשך' if self.focus == 'mode' else
                     'ימינה ושמאלה לבחירת יום    ·    למטה לפרקים' if self.focus == 'days' else
                     'למעלה ולמטה לבחירה    ·    אישור לפתיחת העונות' if all_series else
                     'לצדדים למעבר בין ימים    ·    אישור לפתיחת העונות'))
        for n in range(3):
            put('tab'+str(n), '1' if n == self.mode else '')
            put('high'+str(n), '1' if n == self.mode and self.focus == 'mode' else '')
        for n, date in enumerate([None]+self.days):
            key = str(n)
            size = sum(1 for d in self.week if d['day'] == date) if date else len(self.week)
            put('weekday'+key, relative(date, self.today) if date else 'כל השבוע')
            put('day'+key, date.strftime('%d.%m') if date else count(size))
            put('dots'+key, '1' if size and date else '')
            put('active'+key, '1' if n == self.day else '')
            put('focus'+key, '1' if n == self.day and self.focus == 'days' else '')
        total = len(self.items)
        put('position', '%d   /   %d' % (self.pos+1, total) if total else '')
        put('section', 'הסדרות שלי' if all_series else ('פרקים מהשבוע האחרון' if self.mode else 'פרקים קרובים'))
        put('source', 'חדר ההמתנה, מועדפים והמשך צפייה' if all_series else '')
        put('foot', 'מוצגים חלק מהנתונים השמורים במכשיר' if self.data['limited'] else
            'לפי מידע שמור במכשיר   ·   מועדי השידור עשויים להשתנות')
        self.base = max(0, min(self.pos-1, total-PAGE))
        for n in range(PAGE):
            idx, key = self.base+n, str(n)
            item = self.items[idx] if idx < total else {}
            put('row'+key, fit33(item['title'], 1730) if item else '')
            next_up = self.upcoming.get(item.get('num'))
            detail = details(item) if item else ''
            if all_series:
                detail = ('הפרק הקרוב   ·   '+next_up['day'].strftime('%d.%m') if next_up else 'אין מועד קרוב')
            elif self.private:
                detail = 'פרטי הפרק מוסתרים'
            put('meta'+key, detail)
            put('art'+key, item.get('poster', ''))
            put('he'+key, '1' if item.get('he') else '')
            put('badge'+key, (relative(item['day'], self.today) if not all_series else
                              ('מועדפים' if 'fav' in item['origin'] else 'במעקב')) if item else '')
            put('sel'+key, '1' if item and idx == self.pos else '')
            put('hot'+key, '1' if item and idx == self.pos and self.focus == 'list' else '')
        put('empty', '' if cur else '1')
        put('bg', '' if self.eco else cur.get('bg', ''))
        about(put, cur)
        if not cur:
            empty = not self.data['shows']
            put('headline', 'כאן יופיעו הסדרות שלך' if empty else
                'אין פרקים שמורים ליום הזה' if self.day else 'אין מועדים שמורים לשבוע הזה')
            put('advice', 'לחצו על חיפוש ובחרו מעקב בחדר ההמתנה כדי להוסיף סדרה.' if empty else
                'בחרו יום אחר או לחצו אישור כדי לחזור לכל השבוע.' if self.day else
                'בכל הסדרות אפשר לראות גם סדרות בלי מועד קרוב. פתיחת עונות ב־POV עשויה לעדכן את התאריכים.')
        else:
            if all_series:
                next_up = self.upcoming.get(cur['num'])
                kicker = 'הפרק הקרוב   ·   '+next_up['day'].strftime('%d.%m') if next_up else 'אין מועד שמור לשבוע הקרוב'
                note = details(next_up) if next_up and not self.private else ''
            else:
                date = cur['day']
                kicker = relative(date, self.today)+'    /    '+date.strftime('%d.%m')
                he = cur.get('he')
                note = ('דווח על עברית מובנית' if he.startswith('דווח') else 'נמצאו כתוביות בעברית לפרק הזה') if he else 'אין עדיין מידע על עברית לפרק הזה'
            put('when', kicker)
            put('facts', 'פרטי הפרק מוסתרים' if self.private and not all_series else details(cur))
            put('note', note)
            put('known', '1' if cur.get('he') else '')
        put('planTitle', fit33(cur['title'], 1370, 2) if cur else '')

    def valid(self):
        if (self.u.same() and not self.u.child() and
                self.u.vis('Skin.HasSetting(StudioPrivacy)') == self.private):
            return True
        self.choice = None
        self.close()
        return False

    def choose(self):
        if self.items and self.u.allowed():
            self.choice = dict(kind='tvshow', num=self.items[self.pos]['num'])
            self.close()

    def reload_requests(self):
        if not self.valid() or not self.u.allowed():return
        old={d['num'] for d in self.data['shows'] if 'onyx' in d['origin']}
        self.data=calendar.build(self.u.pov,self.u.subs,connected(),shelf21.hidden(self.u))
        added=[d['num'] for d in self.data['shows'] if 'onyx' in d['origin'] and d['num'] not in old]
        if added:self.mode=2;self.day=0;self.focus='list'
        self.group()
        if added:self.pos=next((i for i,d in enumerate(self.items) if d['num']==added[0]),0)
        self.paint()

    def hold(self, a):
        from studio_core21 import held_slot, media_menu
        if not self.valid() or not self.items:
            return
        n = held_slot(self, a, 4520, PAGE, self.pos-self.base if self.focus == 'list' else -1)
        if 0 <= n < len(self.items)-self.base:
            self.pos, self.focus = self.base+n, 'list'
            self.paint()
            media_menu(self.u, dict(self.items[self.pos], kind='tvshow'), self.choose)

    def onAction(self, action):
        k, y = media_key(self, action)
        if k in (9, 10, 92, 216):
            self.close()
            return
        if k not in (1, 2, 3, 4, 5, 6, 7, 104, 105) or not self.valid():
            return
        if k in (1, 2):
            step = 1 if k == 1 else -1
            if y is not None and y >= 0:
                self.focus = 'mode' if y < 148 or self.mode == 2 else 'days'
            if self.focus == 'mode' or self.mode == 2:
                self.mode = (self.mode+step) % 3
                self.day = 0
                self.focus = 'mode'
            else:
                self.day = (self.day+step) % 8
            self.group()
        elif k == 7:
            if self.focus == 'list':
                self.choose()
                return
            if self.items:
                self.focus = 'list'
            elif self.day and self.week:
                self.day = 0
                self.group()
                self.focus = 'list'
            elif self.mode != 2 and not self.week:
                self.mode, self.day = 2, 0
                self.group()
                self.focus = 'list' if self.items else 'mode'
        elif k in (3, 104) and (self.focus != 'list' or self.pos == 0):
            self.focus = 'days' if self.focus == 'list' and self.mode != 2 else 'mode'
        elif self.focus == 'mode' and self.mode != 2:
            self.focus = 'days'
        elif self.items:
            if self.focus == 'list':
                self.pos = max(0, min(len(self.items)-1, self.pos+{3:-1, 104:-1, 4:1, 105:1, 5:-PAGE, 6:PAGE}[k]))
            self.focus = 'list'
        self.paint()

    def onClick(self, k):
        if getattr(self,'_drag44',None) and self._drag44.active:return
        if getattr(self,'_guard44',0)>0 and k not in (4550,4701,4499,4681):
            if __import__('time').monotonic()<self._guard44:return
        if k==4979:
         import studio_core21
         studio_core21.search_board(self)
         self.reload_requests()
         return
        if not self.valid():
            return
        if k == 4499:
            self.close()
            return
        if 4500 <= k <= 4502:
            self.mode, self.day = k-4500, 0
        elif 4510 <= k <= 4517 and self.mode != 2:
            self.day = k-4510
        elif 4520 <= k < 4520+PAGE and self.base+k-4520 < len(self.items):
            i = self.base+k-4520
            if self.pos == i and self.focus == 'list':
                self.choose()
                return
            self.pos, self.focus = i, 'list'
            self.paint()
            return
        elif k == 4530:
            self.choose()
            return
        else:
            return
        self.focus = 'list'
        self.group()
        self.paint()


def show(u, nested=False):
    if not u.allowed():
        return
    data = calendar.build(u.pov, u.subs, connected(), shelf21.hidden(u))
    if not u.allowed():
        return
    win = Planner('OnyxCalendar40.xml', u.tr('special://skin/'), 'Default', '1080i')
    win.setup(u, data)
    win.doModal()
    choice = win.choice
    del win
    if choice and u.allowed():
        if nested:
            return choice
        u.open_item(choice)
