"""Weekly charts for Onyx. Use the existing home row and profile, with no provider requests."""
from studio_core21 import media_key
import re
import time

import xbmc
import xbmcgui
import week_data31 as data
from studio_core21 import load, describe_move, movement, seconds
from five_about import about


def listing(u, slot, kind, current):
    result = []
    for j in range(min(10, u.count(slot))):
        ref = u.prefix(slot, j)
        rank = seconds(u.get(ref + 'Property(povil_rank)'))
        if not 1 <= rank <= len(current['ids']):
            continue
        num = current['ids'][rank - 1]
        if u.get(ref + 'UniqueID(tmdb)') != num:
            return []
        read = lambda field: u.get(ref + field)
        result.append(dict(rank=rank, num=num, kind=kind, title=u.clean(read('Title') or read('Label')),
                           year=read('Year'), poster=read('Art(poster)'), bg=read('Art(fanart)'),
                           played=bool(seconds(read('PlayCount')) or (kind == 'tvshow' and seconds(read('Property(WatchedEpisodes)')))),
                           change=movement(current['pair'], num, rank)))
    result.sort(key=lambda item: item['rank'])
    if not result or [d['num'] for d in result] != current['ids']:
        return []
    seen, progress = data.collection(u.pov, kind, current['ids'])
    for item in result:
        item['played'] |= item['num'] in seen | progress
    return result


class Weekly(xbmcgui.WindowXMLDialog):
    def setup(self, u, kind, source, current, items, previous, target, now):
        self.u, self.kind, self.source = u, kind, source
        self.current, self.all, self.now = current, items, now
        self.rising = data.movement_list(items)
        self.fresh = data.entries(items, previous)
        self.previous = previous
        self.new_items = None
        self.choice = None
        self.page = 0
        self.is_active = True
        self.is_pulse = False
        self.radar = data.pulse(current, items)
        self.edge = None
        self.unseen = False
        self.index = next((i for i, d in enumerate(items) if d['num'] == target), 0)
        self.button = None
        self.values = {}

    def put(self, key, value):
        value = str(value or '')
        if self.values.get(key) != value:
            self.setProperty(key, value)
            self.values[key] = value

    def onInit(self):
        self.setFocusId(4411)
        self.put('kind', 'סרטים' if self.kind == 'movie' else 'סדרות')
        self.put('asof', time.strftime('%d.%m  ·  %H:%M', time.localtime(self.current['at'])))
        for i, (day, _) in enumerate(data.series(self.current, '', self.now)):
            self.put('day%d' % i, day)
        self.draw()

    def active(self):
        return self.u.allowed() and self.is_active

    def contenders(self):
        import expand43
        nums = self.radar['edge']
        self.edge = []
        if not nums:
            return
        cards = expand43.stored(self.u)
        missing = [dict(kind=self.kind, num=n) for n in nums if self.kind + ':' + n not in cards]
        if missing:
            more = expand43.fetch(self, 'על סף העשירייה', lambda valid:
                                  expand43.expand(self.u, missing, valid, kind=self.kind))
            if more is None:
                if not cards:
                    self.edge = None
                    return
            else:
                cards.update(more)
        seen, progress = data.collection(self.u.pov, self.kind, nums)
        for i, num in enumerate(nums, 11):
            row = cards.get(self.kind + ':' + num)
            if row and row.get('title'):
                self.edge.append(dict(row, rank=i, played=num in seen | progress, change='',
                                      title=self.u.clean(row['title']), reason='על סף העשירייה'))
        if not self.edge:
            self.edge = None

    def radar_labels(self):
        earlier = self.radar['at']
        if self.page == 3:
            text = 'המקומות הבאים בדירוג השבועי של הבילד'
            empty = 'עוד אין מספיק צפיות' if not self.radar['edge'] else 'לטעינה חוזרת בחרו שוב ״על הסף״'
        elif self.page == 2:
            text = 'היו בעשירייה השבוע, יצאו ממנה וחזרו היום'
            empty = 'עדיין אין חזרות לעשירייה השבוע'
        else:
            text = ('השינוי מאז ' + time.strftime('%H:%M  ·  %d.%m', time.localtime(earlier))
                    if earlier else 'ההשוואה תתחיל אחרי הדירוג הבא של הבילד')
            empty = 'השבוע אף אחד לא עקף בעשירייה' if earlier else text
        self.put('hint', text)
        self.put('empty', '' if self.items else empty)

    def pool(self):
        if self.is_pulse:
            return (self.radar['rising'], self.radar['passes'], self.radar['returns'], self.edge or [])[self.page]
        if self.page == 2 and self.new_items is None:
            new = data.releases(self.u.pov, self.kind, self.previous, self.now, [i['num'] for i in self.fresh])
            seen, progress = data.collection(self.u.pov, self.kind, [i['num'] for i in new])
            for d in new:
                d['title'] = self.u.clean(d['title'])
                d['played'] = d['num'] in seen | progress
            self.new_items = self.fresh + new
        items = (self.all, self.rising, self.new_items)[self.page]
        return [d for d in items if not self.unseen or not d['played']]

    def draw(self):
        if not self.u.allowed():
            self.close()
            return
        self.items = self.pool()
        self.index = min(max(0, self.index), max(len(self.items)-1, 0))
        anchor=getattr(self,'_anchor44',None)
        if anchor and self.index!=anchor[0]:self._anchor44=anchor=None
        self.start = min(anchor[1],max(0,len(self.items)-5)) if anchor else (self.index // 5) * 5
        if not self.items and self.button is None:
            self.button = self.page
        labels = (('בתנועה', 'מי עקף את מי', 'חזרו לעשירייה', 'על הסף', 'השבוע בבילד') if self.is_pulse else
                  ('העשירייה', 'מזנקים בבילד', 'מאז הביקור האחרון', 'טרם ראיתי', 'הדופק של הבילד'))
        self.put('heading', 'הדופק של הבילד' if self.is_pulse else 'השבוע בבילד')
        self.put('pulse', '1' if self.is_pulse else '')
        for i, label in enumerate(labels):
            self.put('label%d' % i, label)
        self.put('active', self.page + 1)
        self.put('tab', self.button + 1 if self.button is not None else '')
        self.put('filter', '1' if self.unseen else '')
        self.put('num', '%d  /  %d' % (self.index + 1, len(self.items)) if self.items else '')
        self.put('section', ('השינוי בשעות האחרונות' if self.radar['at'] else 'העשירייה עכשיו',
                            'עקיפות בעשירייה', 'חזרו לעשירייה', 'על סף העשירייה')[self.page] if self.is_pulse else ('הדירוג השבועי', 'מזנקים בבילד', 'מאז הביקור בדירוג')[self.page])
        self.put('cursor', self.index - self.start + 1 if self.items and self.button is None else '')
        for i in range(5):
            group = 'tile%d.' % i
            j = self.start + i
            item = self.items[j] if j < len(self.items) else {}
            self.put(group + 'title', item.get('title'))
            self.put(group + 'art', item.get('poster'))
            rank = item.get('rank') or 0
            self.put(group + 'rank', rank if rank <= 10 else '')
            self.put(group + 'edge', rank if rank > 10 else '')
            change = item.get('change', '')
            self.put(group + 'new', 'חדש' if change == 'new' or (not self.is_pulse and item.get('reason')) else '')
            self.put(group + 'up', change[2:] if change.startswith('up') else '')
            self.put(group + 'down', change[4:] if change.startswith('down') else '')
        d = self.items[self.index] if self.items else {}
        self.put('art', d.get('bg'))
        about(self.put, d, [self.items[k] for k in (self.index+1,self.index-1,self.index+2) if 0<=k<len(self.items)])
        self.put('title', d.get('title'))
        self.put('rank', d.get('rank'))
        self.put('meta', '   ·   '.join(x for x in [self.u.clean(d.get('year')), 'כבר צפית' if d.get('played') else '',
                 d.get('reason') or describe_move(d.get('change', ''))] if x))
        values = data.series(self.current, d.get('num'), self.now)
        for i, (_, rank) in enumerate(values):
            if rank:
                height = 22 + 12 * (10 - rank)
                bar = self.getControl(4800 + i)
                bar.setHeight(height)
                bar.setPosition(709 - i * 94, 508 - height)
                self.getControl(4810 + i).setPosition(690 - i * 94, 467 - height)
            self.put('point%d' % i, rank)
        present = [rank for _, rank in values if rank]
        self.put('chart', '1' if present else '')
        self.put('caption', ('שיא השבוע   ' + str(min(present))) if len(present) > 1 else 'יום אחד בעשירייה' if present else 'אין מיקום בעשירייה בימים שנמדדו')
        if self.is_pulse:
            self.radar_labels()
            return
        shared = self.current.get('shared')
        baseline = self.current.get('baseline')
        compare = 'לעומת דירוג הבילד בסוף ' + baseline if baseline else 'אין עדיין דירוג משותף להשוואה'
        if self.page == 2:
            last = self.previous.get('when')
            hint = ('מהביקור ב־' + time.strftime('%d.%m', time.localtime(last)) + '   ·   לפי המידע שנשמר במכשיר') if last else 'המעקב מתחיל בביקור הזה'
        elif self.page == 1:
            hint = compare if shared else 'לעומת הדירוג הקודם שנשמר במכשיר'
        else:
            hint = 'הדירוג השבועי בבילד' if shared else 'דירוג הבילד   ·   השינויים לפי המכשיר'
            if baseline:
                hint += '   ·   השינוי מסוף ' + baseline
            if self.unseen:
                hint = 'המיקום המקורי בבילד נשמר גם בסינון'
        self.put('hint', hint)
        empty = 'אין כרגע עליות בדירוג'
        if self.unseen:
            empty = 'כבר ראיתם הכול כאן'
        elif self.page == 1 and not self.current['pair'].get('before'):
            if not shared:
                empty = 'העליות יופיעו אחרי שינוי בדירוג'
            elif not baseline:
                empty = 'אין עדיין דירוג משותף להשוואה'
        elif self.page == 2:
            empty = 'אין שינויים מאז הביקור הקודם' if self.previous else 'מהביקור הבא נציג כאן את השינויים'
        self.put('empty', '' if d else empty)

    def choose(self):
        if self.button is not None:
            if self.button == 4:
                self.is_pulse = not self.is_pulse
                self.page, self.unseen = 0, False
            elif self.is_pulse:
                self.page = self.button
                if self.page == 3 and self.edge is None:
                    self.contenders()
            elif self.button == 3:
                self.unseen = not self.unseen
            else:
                self.page = self.button
            self._anchor44 = None
            self.index = 0
            self.button = None
            self.draw()
        elif self.items:
            self.choice = self.items[self.index]
            self.close()

    def hold(self, a):
        from studio_core21 import held_slot, media_menu
        if not self.items or not self.u.allowed():
            return
        n = held_slot(self, a, 4600, 5, self.index-self.start if self.button is None else -1)
        if 0 <= n < len(self.items)-self.start:
            self.index, self.button = n+self.start, None
            self.draw()
            media_menu(self.u, self.items[self.index], self.choose)

    def onAction(self, a):
        key, touch = media_key(self, a)
        if not key:
            return
        if touch is not None and key in (1, 2):
            if 115 <= touch <= 250 and self.button is None:
                self.button = self.page
            elif touch >= 590 and self.items:
                self.button = None
        if key in (9, 10, 92, 216, 247) or not self.u.allowed():
            self.close()
        elif key == 7:
            self.choose()
        elif key in (1, 2, 3, 4, 5, 6, 104, 105):
            if key == 3:
                self.button = self.page
            elif key == 4:
                if self.items:
                    self.button = None
            elif self.button is not None:
                self.button = (self.button + (1 if key in (1, 6, 105) else -1)) % 5
            else:
                self.index += {1: 1, 2: -1, 5: -5, 6: 5, 104: -1, 105: 1}[key]
            self.draw()

    def onClick(self, k):
        if getattr(self,'_drag44',None) and self._drag44.active:return
        if getattr(self,'_guard44',0)>0 and k not in (4550,4701,4499,4681):
            if __import__('time').monotonic()<self._guard44:return
        if k==4979:
         import studio_core21
         studio_core21.search_board(self);return
        if k == 4701 or not self.u.allowed():
            self.close()
        elif 4500 <= k <= 4504:
            self.button = k - 4500
            self.choose()
        elif 4600 <= k <= 4604:
            j = self.start + k - 4600
            if j < len(self.items):
                if self.button is None and self.index == j:
                    self.choose()
                else:
                    self.button, self.index = None, j
                    self.draw()


def show(u, kind, target, pulse=False):
    from tonight23 import can_open
    if kind not in ('movie', 'tvshow') or (target and not re.fullmatch('[1-9][0-9]{0,7}', target)):
        return
    slot, tab, source = (5011, 'movies', 'movie') if kind == 'movie' else (5021, 'tv', 'tv')
    def valid():
        return (u.allowed() and u.p('povil.tab') == tab and u.vis('Window.IsActive(home)') and
                u.vis('System.AddonIsEnabled(plugin.program.kodipovilwizard)') and
                can_open(u))
    if not valid():
        return
    # Keep the button in place from the first frame, even on a cold start.
    # Never use the Trakt fallback as the community chart.
    if u.p('povil.community.' + source) != '1':
        if u.p('povil.community.fallback.' + source):
            u.note('דירוג הבילד אינו זמין כרגע')
        else:
            u.note('דירוג הבילד נטען, נסו שוב בעוד רגע')
        return
    # A context menu can return while POV refreshes the home container.
    # Retry only a verified chart, without sending another network request.
    deadline = time.monotonic() + 1.25
    top_path = u.root / 'addon_data/plugin.program.kodipovilwizard/community_top.json'
    history = load(u.store / 'charts.json', 2800)
    previous_stamp = None
    current = {}
    while valid():
        now = int(time.time())
        busy = u.vis('Container(%d).IsUpdating' % slot)
        if not busy:
            try:
                stat = top_path.stat()
                stamp = stat.st_mtime_ns, stat.st_size
            except OSError:
                stamp = None
            if stamp is None or stamp != previous_stamp:
                current = data.snapshot(load(top_path, 32000), source, history, now) if stamp else {}
                previous_stamp = stamp if current else None
        if current and (not target or target in current['ids']) and not busy:
            items = listing(u, slot, kind, current)
            if items and not u.vis('Container(%d).IsUpdating' % slot):
                break
        if time.monotonic() >= deadline:
            u.note('הדירוג השתנה, אפשר לפתוח אותו שוב מהכרזה')
            return
        if u.mon.waitForAbort(.085):
            return
    else:
        return
    session = u.p('povil.community.session') or str(now)
    path = u.store / ('weekly-' + source + '.json')
    record = data.visit(load(path, 2400), session, kind, current, now)
    if not valid():
        return
    dialog = Weekly('OnyxWeekly31.xml', u.tr('special://skin/'), 'Default', '1080i')
    dialog.setup(u, kind, source, current, items, record['previous'], target, now)
    dialog.is_pulse = pulse
    # Opening Pulse must not move the "since last visit" date in the weekly view.
    if not pulse:
        u.save(path, record)
    dialog.doModal()
    dialog.is_active = False
    selected = dialog.choice
    del dialog
    if selected and valid():
        u.open_item(selected)
