"""Recent episodes and Hebrew subtitle matches from the active profile, on demand."""
import datetime as dt
import time
import threading
import fresh42
import evidence43
from pathlib import Path

import lineup40 as cal
import plan40
import shelf21
from studio_core21 import availability, digest, fit33, held_slot, load, media_menu, media_key, rows, tmdb_art, search_board
from five_about import about

PAGE = 5


def collect(base, subs, services=(), hidden=(), today=None, now=None, ctx=None):
    base = Path(base)
    today = today or dt.date.today()
    now = time.time() if now is None else now
    if ctx is not None:
        try:
            ctx['mtime'] = (Path(subs)/'he_avail_cache.json').stat().st_mtime_ns
        except OSError:
            ctx['mtime'] = None
        ctx.update(movies=[], hidden=set(hidden))
    cache = evidence43.profile_info(subs,now)
    data = cal.build(base, subs, services, hidden, today, now, cache)
    # Show the first unwatched episode on the newest day per show.
    chosen = {}
    for rec in sorted(data['events'], key=lambda r: r['day'], reverse=True):
        if not 0 <= (today-rec['day']).days < 7:
            continue
        premiere = rec['episode'] == 1 and rec['season'] > 1
        chosen.setdefault(rec['num'], dict(rec, kind='tvshow', tag='עונה חדשה' if premiere else 'פרק חדש'))
    items = list(chosen.values())
    titles = {}
    board,names,existing=cal.movie_sources(base)
    if any(k.startswith('tt') for k in cache):
        from types import SimpleNamespace
        evidence43.mapped(SimpleNamespace(pov=base),[dict(num=str(n),kind='movie') for n,_ in names],cache)
    for n,name in names:
        key = str(cal.number(n))
        if key == '0' or digest(('film', key)) in hidden:
            continue
        if ctx is not None and key in existing:
            ctx['movies'].append(key)
        he = availability(cache, key, now=now)
        if not he:
            continue
        # This is the time of a successful local match, not an upload date.
        try:
            date = dt.date.fromtimestamp(float(cache[key+':movie:0:0:he']['ts']))
        except (ValueError, OverflowError, OSError, TypeError):
            continue
        if 0 <= (today-date).days < 7:
            titles[key] = dict(num=key, title=cal.text(name), he=he, day=date, kind='movie',
                               tag='עברית מובנית' if he.startswith('דווח') else 'נמצאה עברית')
    if titles:
        keys = list(titles)
        sql = "SELECT media_id FROM watched_status WHERE db_type='movie' AND media_id IN ("+','.join('?' for _ in keys)+')'
        for src in ['watched.db']+[k+'cache.db' for k in data['services']]:
            for n, in rows(base/src, sql, keys):
                titles.pop(str(n), None)
        for start in range(0, len(keys), 12):
            batch = keys[start:start+12]
            sql = "SELECT tmdb_id,meta FROM metadata WHERE db_type='movie' AND length(meta)<=180000 AND tmdb_id IN ("+','.join('?' for _ in batch)+')'
            for n, raw in rows(base/'metacache.db', sql, batch):
                item = titles.get(str(n))
                info = cal.decode(raw)
                if isinstance(info,dict) and info.get('adult'):titles.pop(str(n),None)
                if not item or not isinstance(info, dict) or str(info.get('tmdb_id')) != str(n) or info.get('adult'):
                    continue
                title = cal.text(info.get('title')) or item['title']
                if title:
                    items.append(dict(item, title=title, poster=tmdb_art(info.get('poster')), bg=tmdb_art(info.get('fanart'))))
                    titles.pop(str(n))
    for n,item in titles.items():
        if n in board:
            items.append(dict(item,poster=tmdb_art(board[n].get('poster')),bg=tmdb_art(board[n].get('bg'))))
    if ctx is not None:
        ctx.update(items=items, data=data, cache=cache)
    return sorted(items, key=lambda r: r['day'], reverse=True)


class Arrivals(plan40.Planner):
    def setup(self, u, data, ctx=None):
        self.u, self.data, self.choice = u, data, None
        self.private = u.vis('Skin.HasSetting(StudioPrivacy)')
        self.eco = u.p('studio.eco') == '1'
        self.last = {}
        self.ctx, self.busy, self.offline = ctx, bool(ctx), False
        self.abort, self.lock = threading.Event(), threading.RLock()
        self.started = self.moved = False
        self.mode = 0
        self.focus = 'list'
        self.group()

    def onInit(self):
        super().onInit()
        if self.ctx and not self.started:
            self.started = True
            threading.Thread(target=self.update_data, name='OnyxUpdates', daemon=True).start()

    def close(self):
        self.abort.set()
        super().close()

    def active(self):
        return not self.abort.is_set() and self.u.allowed() and not self.u.vis('Player.HasVideo')

    def update_data(self):
        try:
            fresh42.refresh(self.u, self.ctx, self.active, self.abort.wait, self.receive)
        except InterruptedError:
            pass
        except Exception:
            if self.active():
                self.receive(self.data, True, True)

    def receive(self, data, done, offline):
        with self.lock:
            if not self.active() or not self.valid():
                return
            self.busy, self.offline = not done, offline
            if self.moved and self.items:
                # Never swap out a poster between first touch and confirmation.
                by_id = {fresh42.identity(d):d for d in self.data}
                by_id.update((fresh42.identity(d),d) for d in data)
                data = list(by_id.values())
            if data != self.data:
                selected = fresh42.identity(self.items[self.pos]) if self.items else None
                self.data = list(data)
                self.group()
                if self.items and not self.moved:
                    self.focus = 'list'
                if selected:
                    self.pos = next((i for i,d in enumerate(self.items) if fresh42.identity(d)==selected),0)
            self.paint()

    def group(self):
        self.items = [d for d in self.data if (True, d['kind'] == 'movie', d['kind'] == 'tvshow', bool(d['he']))[self.mode]]
        self.pos = self.base = 0
        if not self.items:
            self.focus = 'mode'

    def paint(self):
        put = self.put
        total = len(self.items)
        cur = self.items[self.pos] if total else {}
        put('position', '%02d   /   %02d' % (self.pos+1, total) if total else '')
        source = cur.get('source')
        put('bg', 'povil/studio/cinema15.png' if source=='starter' else '' if self.eco else cur.get('bg', ''))
        put('section', 'בודק עדכונים אישיים…' if self.busy else 'הצעות להתחלה' if source=='starter' else 'הצעות מהבילד' if source=='build' else
            'הצעות בשבילכם' if source else 'השבוע   /   מעקב ומועדפים')
        put('title', fit33(cur['title'], 1140, 2) if total else 'אין עדכונים בסינון הזה' if self.data else
            'בודק מה התחדש…' if self.busy else 'אין חיבור למקור המידע' if self.offline else 'אין עדכונים השבוע')
        if source:
            put('fact', ('הצעה להתחלה' if source=='starter' else 'מומלצי הבילד' if source=='build' else 'פופולרי עכשיו')+'    /    '+('סרט' if cur['kind']=='movie' else 'סדרה'))
            put('note', 'אין כרגע מידע עדכני. לצפייה נדרש חיבור לרשת.' if source=='starter' else cur['he'] or 'לחצו על חיפוש והוסיפו סרט או סדרה למעקב')
        elif cur:
            details = cur['tag']
            if cur['kind'] == 'tvshow' and not self.private:
                details += '    ·    '+plan40.details(cur)
            put('fact', details+'    /    '+cur['day'].strftime('%d.%m'))
            put('note', cur['he'] or 'תאריך השידור עשוי להשתנות')
        else:
            put('fact', '')
            put('note', 'אפשר לבחור סינון אחר' if self.data else 'כאן יופיעו פרקים חדשים וסרטים שתורגמו.')
        about(put, cur, [self.items[k] for k in (self.pos+1,self.pos-1,self.pos+2) if 0<=k<len(self.items)])
        put('hint', 'אישור לפתיחת העונות' if cur.get('kind') == 'tvshow' else 'אישור לניגון' if cur else '')
        for i in range(4):
            put('mode'+str(i), '1' if i == self.mode else '')
            put('hot'+str(i), '1' if i == self.mode and self.focus == 'mode' else '')
        self.base = max(0, min(self.base, self.pos, max(0, total-PAGE)))
        if self.pos >= self.base+PAGE:
            self.base = self.pos-PAGE+1
        for n in range(PAGE):
            key, idx = str(n), self.base+n
            d = self.items[idx] if idx < total else {}
            put('label'+key, fit33(d['title'], 770, 2) if d else '')
            put('tag'+key, d.get('tag', ''))
            put('poster'+key, d.get('poster', ''))
            put('icon'+key, 'povil/studio/favfilm.png' if d.get('kind')=='movie' else 'povil/studio/favshow.png')
            put('sel'+key, '1' if d and idx == self.pos and self.focus == 'list' else '')

    def choose(self):
        if self.items and self.valid() and self.u.allowed():
            self.choice = self.items[self.pos]
            self.close()

    def hold(self, action):
        if not self.valid() or not self.items:
            return
        slot = held_slot(self, action, 4600, PAGE, self.pos-self.base if self.focus == 'list' else -1)
        if 0 <= slot < min(PAGE, len(self.items)-self.base):
            self.pos, self.focus = self.base+slot, 'list'
            self.paint()
            media_menu(self.u, self.items[self.pos], self.choose)

    def onAction(self, action):
        with self.lock:
            if action.getId() in (1,2,3,4,5,6,7,101,117,411,501,511,521):
                self.moved = True
            self._onAction(action)

    def _onAction(self, action):
        k, y = media_key(self, action)
        if k in (9, 10, 92, 216):
            self.close()
            return
        if k not in (1, 2, 3, 4, 5, 6, 7, 104, 105) or not self.valid():
            return
        if k in (1, 2, 5, 6):
            step = {1:1, 2:-1, 5:-PAGE, 6:PAGE}[k]
            if y is not None and y >= 0:
                self.focus = 'mode' if y < 490 or not self.items else 'list'
            if self.focus == 'mode':
                self.mode = (self.mode+step) % 4
                self.group()
            else:
                self.pos = max(0, min(len(self.items)-1, self.pos+step))
        elif k == 7 and self.focus == 'list':
            self.choose()
            return
        elif k in (3, 104):
            self.focus = 'mode'
        elif self.items:
            self.focus = 'list'
        self.paint()

    def onClick(self, k):
        if getattr(self,'_drag44',None) and self._drag44.active:return
        if getattr(self,'_guard44',0)>0 and k not in (4550,4701,4499,4681):
            if __import__('time').monotonic()<self._guard44:return
        if k==4979:
            search_board(self);return
        with self.lock:
            self.moved = True
            self._onClick(k)

    def _onClick(self, k):
        if not self.valid():
            return
        if k == 4499:
            self.close()
            return
        if 4500 <= k < 4504:
            self.mode, self.focus = k-4500, 'list'
            self.group()
        elif 4600 <= k < 4600+PAGE and self.base+k-4600 < len(self.items):
            idx = self.base+k-4600
            if self.pos == idx and self.focus == 'list':
                self.choose()
                return
            self.pos, self.focus = idx, 'list'
        else:
            return
        self.paint()


def show(u):
    if not u.allowed():
        return
    ctx = {}
    data = collect(u.pov, u.subs, plan40.connected(), shelf21.hidden(u), ctx=ctx)
    ctx['suggestions'] = [] if data else fresh42.recommendations(u, ctx)
    if not u.allowed():
        return
    win = Arrivals('OnyxArrivals41.xml', u.tr('special://skin/'), 'Default', '1080i')
    win.setup(u, data or ctx["suggestions"], ctx)
    win.doModal()
    choice = win.choice
    del win
    if choice and u.allowed():
        u.open_item(choice)
