"""Fullscreen Onyx browsing. One modal with a reversible, bounded navigation stack."""
import json
import time
import xbmcgui
from studio_core21 import fit33, held_slot, load, media_key, media_menu, obj, rows
import memory51 as mem

MODES = ('סדר יציאה', 'סדר העלילה', 'רק מה שחשוב', 'סרטים בלבד')
SLOTS = 6


def join(*values):
    return '    ·    '.join(str(x) for x in values if x)


from deep62 import short
from five_about import about


def locator(d):
    s, e = d.get('season'), d.get('episode')
    if not s:
        return ''
    return 'עונה %d' % s + ('  ·  פרק %d' % e if e else '')


def home(u, kind):
    slot = 5021 if kind == 'tvshow' else 5011
    items = []
    for i in range(u.count(slot)):
        label = u.prefix(slot, i)
        d = u.title(label)
        if not d or d['kind'] != kind:
            continue
        place = u.get(label+'Property(povil_rank)')
        d.update(text=u.clean(u.get(label+'Plot')), logo=u.get(label+'Art(clearlogo)'),
                 place=int(place) if place.isdigit() else 0,
                 rank=place if u.p('povil.community.'+('movie' if slot == 5011 else 'tv')) == '1' else '')
        d['own'] = d.get('rating')
        items.append(d)
    if items:
        from badges23 import select
        select(u, items, {}, 0, False, u.allowed)
    if all(d['place'] for d in items):
        items.sort(key=lambda d:d['place'])
    else:
        # A row the viewer chose has no places; what comes first in it stands at its right end.
        for d in items:
            d['place'] = 0
        if u.get(u.prefix(slot, 0)+'Property(povil_rtl)') == '1':
            items.reverse()
    return items


def told(u, kind):
    """The id that POV and Umbrella tell the whole Kodi while they play (of an episode: its show's). What stayed behind from another film does not count."""
    ids = obj(u.p('script.trakt.ids'))
    num, imdb, plays = str(ids.get('tmdb') or ''), str(ids.get('imdb') or ''), u.get('VideoPlayer.IMDBNumber')
    if not mem.ID.fullmatch(num) or ('tvdb' not in ids if kind == 'tvshow' else ids.get('tvdb')) or (imdb and imdb != plays):
        return ''
    return num


def source(u, playing=False):
    prefix = 'VideoPlayer.' if playing else 'ListItem.'
    get = lambda k:u.get(prefix+k)
    series = get('TVShowTitle')
    title = series or get('Title')
    episode = get('DBType') in ('episode','season')
    kind = 'tvshow' if episode or series or get('DBType') == 'tvshow' else 'movie'
    num = '' if episode else get('UniqueID(tmdb)')
    if not playing and not mem.ID.fullmatch(num):
        from urllib.parse import urlsplit, parse_qs
        try:
            uri = urlsplit(get('FolderPath'))
            field = {'plugin.video.pov':'tmdb_id', 'plugin.video.umbrella':'tmdb'}.get(uri.netloc)
            if field and uri.scheme == 'plugin':
                num = parse_qs(uri.query).get(field,[''])[0]
        except ValueError:
            pass
    if (playing and series) or (not mem.ID.fullmatch(num) and (playing or (episode and series))):
        # An episode's TMDb ID belongs to the episode, not necessarily to the show.
        if playing:
            num = told(u, kind)
            if num:
                return dict(num=num, kind=kind, title=title, bg=get('Art(fanart)'), year=get('Year'), played=0, imdb='')
        matches = set()
        year = get('Year')
        for ident, raw in rows(u.pov/'metacache.db', 'SELECT tmdb_id,meta FROM metadata WHERE db_type=? AND length(meta)<220000 AND (instr(meta,?) OR instr(meta,?)) ORDER BY rowid DESC LIMIT 60',
                               (kind, json.dumps(title), json.dumps(title, ensure_ascii=False))) if title else ():
            m = obj(raw)
            if title and title in (m.get('title'), m.get('original_title'), m.get('english_title')):
                if series or not year or year == str(m.get('year')):
                    matches.add(str(ident))
        num = matches.pop() if len(matches) == 1 else ''
    if not mem.ID.fullmatch(num):
        return
    return dict(num=num, kind=kind, title=title, bg=get('Art(fanart)'), year=get('Year'),
                played=0 if playing else get('PlayCount'), imdb='' if episode else get('UniqueID(imdb)'))


class Cinema(xbmcgui.WindowXMLDialog):
    def setup(self, u, mode, items, playing=False):
        self.u, self.playing = u, playing
        self.history = mem.History(u)
        if mode != 'home':
            self.history.prime(items)
        self.library = mem.Collection(self.history)
        self.stack, self.cache, self.props = [], {}, {}
        self.choice, self.closed, self.status = None, False, ''
        self.pref = load(u.store/'journey51.json', 8192)
        self.pref = self.pref if isinstance(self.pref, dict) else {}
        self.mask = self.pref.get('mask', self.u.vis('Skin.HasSetting(StudioPrivacy)')) is not False
        self.offline = False
        self.view(mode, items or self.library.covers(self.pref), draw=False)

    def active(self):
        return (not self.closed and self.u.allowed() and
                self.history.private == self.u.vis('Skin.HasSetting(StudioPrivacy)') and
                (not self.playing or self.u.vis('Player.HasVideo')))

    def view(self, mode, items, index=0, context=None, draw=True, push=True):
        if draw and push:
            self.stack.append((self.mode, self.items, self.index, self.start, self.context, self.button, self.offline))
            if len(self.stack) > 12:
                self.stack.pop(0)
        if mode == 'home':
            self.history.prime(items)
            for item in items:
                self.history.mark(item)
        self.mode, self.items, self.index = mode, items, index
        self.context, self.button = context, None
        self.start = min(max(0, index-1), max(0, len(items)-SLOTS))
        self.offline = False
        if draw:
            self.paint()

    def number(self, j):
        """A poster in the hall carries its place in the chart, also when another title of the chart could not be shown."""
        return (self.items[j].get('place') if self.mode == 'home' else 0) or j+1

    def back(self):
        if not self.stack:
            self.closed = True
            self.close()
            return
        self.mode, self.items, self.index, self.start, self.context, self.button, self.offline = self.stack.pop()
        if self.mode == 'covers':
            self.items = self.library.covers(self.pref)
        self.paint()

    def onInit(self):
        self.setFocusId(4411)
        if self.mode == 'find':
            self.view('covers', self.library.covers(self.pref), push=False)
            self.locate()
            return
        if self.mode == 'trip':
            item = self.items[0]
            self.view('covers', self.library.covers(self.pref), push=False)
            self.resolve(item)
            return
        if self.mode == 'opening':
            self.cast(self.items[0])
            if self.mode == 'opening':
                self.closed = True
                self.close()
            return
        self.paint()

    def put(self, k, value):
        v = str(value or '')
        if self.props.get(k) != v:
            self.props[k] = v
            self.setProperty(k, v)

    def path(self, i, mode=None, push=True):
        selected = self.library.order(i, self.pref) if mode is None else mode
        if type(selected) != int or selected not in self.library.options(i):
            selected = 0
        items = self.library.path(i, selected)
        self.view('route', items, mem.following(items) or 0, (i, selected), push=push)

    def kinds(self, d):
        """How many films and seasons there are in a journey."""
        known = self.__dict__.setdefault('sorts', {})
        n = d['number']
        if n not in known:
            path = self.library.path(n, self.library.order(n, self.pref))
            tv = sum(x['kind'] == 'tvshow' for x in path)
            known[n] = '%d %s' % (len(path), 'סרטים' if not tv else 'סרטים ועונות' if tv < len(path) else 'פרקים' if all(x.get('episode') for x in path) else 'עונות')
        return known[n]

    def persist(self):
        self.__dict__.pop('sorts', None)
        if self.active() and not self.u.save(self.u.store/'journey51.json', self.pref):
            self.u.note('הבחירה תישמר רק עד שתצאו מכאן')

    def hidden(self, index):
        first = mem.following(self.items) if self.mode == 'route' and self.mask else None
        return first is not None and index > first and not self.items[index]['seen'] and not self.items[index].get('revealed')

    def describe(self, d):
        mode = self.mode
        title, meta, text = d['title'], '', d.get('text', '')
        color, accent, side = 'FFD697', '', ''
        play = 'לעונות' if d.get('kind') == 'tvshow' else 'ניגון'
        if mode == 'covers':
            heading = 'המסע המלא'
            color = d['color']
            path = self.library.path(d['number'], self.library.order(d['number'], self.pref))
            tv = sum(x['kind']=='tvshow' for x in path)
            accent = 'אירוע בין סדרות' if d.get('episode') else ('סרטים וסדרות' if tv and tv<len(path) else 'סדרות' if tv else 'אוסף סרטים')
            meta = join(self.kinds(d), 'ראיתם %d' % d['complete'] if d['complete'] else 'עוד לא התחלתם')
            if self.history.private:
                meta = join(self.kinds(d), 'היסטוריה מוסתרת')
            side = 'לראות הכול לפי הסדר'
            buttons = ['להתחיל', 'לבחור מסע', 'חיפוש לפי שם']
        elif mode == 'route':
            i, selected = self.context
            name, _, color = self.library.routes[i][:3]
            heading = 'המסע המלא   /   '+name
            done, first = sum(x['done'] for x in self.items), mem.following(self.items)
            accent = join(MODES[selected] + ('  ·  המלצה' if selected in (1, 2) else ''), 'מספר %d' % (self.index+1))
            side = 'היסטוריה מוסתרת' if self.history.private else 'ראיתם %d מתוך %d' % (done, len(self.items))
            meta = join(locator(d) or ('סרט קצר' if d.get('minutes',100)<40 else 'סרט'), d.get('aired', d.get('year')), ('%s דקות' % d['minutes']) if d.get('minutes') else '', d['state'])
            left = [x for x in self.items if not x['done']]
            if first is None:
                text = 'ראיתם הכול! אפשר לחזור לכל אחד מהם.'
            elif all(x.get('minutes') for x in left):
                mins = sum(x['minutes'] for x in left)
                text = 'נשארו לכם עוד %d דקות של צפייה.' % mins if mins<120 else 'נשארו לכם עוד %d שעות ו־%d דקות של צפייה.' % divmod(mins, 60)
            else:
                text = join('הבא בתור', self.items[first]['title'], locator(self.items[first]))
            if self.hidden(self.index):
                title, meta, text = 'מה מחכה כאן?', 'מוסתר כדי לא להרוס לכם', 'לחיצה תגלה רק את זה. כל השאר יישאר מוסתר.'
                play = 'לגלות'
            elif d.get('season'):
                play = 'לפרקי העונה'
                if d.get('next_ep'):
                    text = 'הפרק הבא בעונה   ·   פרק %d' % d['next_ep']
            buttons = [play, 'לאן ממשיכים?' if len(self.library.options(i))>1 else 'לבא בתור', 'בחירת סדר' if len(self.library.options(i))>1 else 'כל הרשימה',
                       'להראות את ההמשך' if self.mask else 'להסתיר את ההמשך', 'כל המסעות']
            if not self.hidden(self.index) and d.get('episode'):
                text = 'העונה תיפתח ישר על הפרק הנכון.'
            elif not self.hidden(self.index) and first is not None and not all(x.get('minutes') for x in left) and not d.get('next_ep'):
                text = 'מסודר לפי התאריך שבו כל סרט וכל עונה יצאו.' if not selected and any('.' in x['token'] for x in self.items) else ('זה הסדר המומלץ. חלק מהסיפורים קורים באותו זמן.' if selected==1 else 'אפשר להתחיל מאיפה שרוצים.')
        elif mode == 'cast':
            heading, accent = 'איפה ראיתי אותו?', self.context['title']
            meta = 'בתפקיד  '+d['role'] if d.get('role') else 'בצוות השחקנים'
            side, color = 'שחקנים', '8EE2CF'
            text = 'בחרו שחקן או שחקנית, ונראה לכם איפה עוד הם שיחקו. מה שכבר ראיתם יופיע ראשון.'
            if self.u.vis('Skin.HasSetting(StudioPrivacy)'):
                text = 'במצב פרטיות לא רואים כאן מה כבר ראיתם.'
            buttons = ['איפה עוד?', 'בחירת שחקן']
        elif mode == 'works':
            actor = self.context[0]
            heading, color = 'עוד עם '+actor['title'], '8EE2CF'
            if d.get('date'):
                when = '.'.join(reversed(d['date'].split('-')))
            else:
                when = ''
            accent = join(d['state'], when) or ('מהרשימות שלכם' if self.offline else 'עוד לא ראיתם')
            meta = join(d['year'], 'סדרה' if d['kind']=='tvshow' else 'סרט', 'בתפקיד  '+d['role'] if d.get('role') else '')
            text = 'ראיתם פרקים מהסדרה, אבל אולי לא את הפרקים עם התפקיד הזה.' if d['seen'] and d['kind']=='tvshow' else ''
            seen = sum(x['seen'] for x in self.items)
            side = ('היסטוריה מוסתרת' if self.history.private else
                    'ראיתם %d' % seen if seen else '%d סרטים וסדרות' % len(self.items))
            if not seen and not self.history.private:
                text = 'עוד לא ראיתם אף אחד מאלה.'
            buttons = ['חזרה לשחקנים'] if self.playing else [play, 'חזרה לשחקנים']
            if self.context[1] and any(x['seen'] for x in self.context[1]):
                buttons.append('כל התפקידים' if self.items is not self.context[1] else 'רק מה שראיתי')
        else:
            movie = d['kind'] == 'movie'
            heading = 'אולם הקולנוע   /   '+('סרטים' if movie else 'סדרות')
            color = 'FFD697' if movie else '86E7DF'
            accent = 'מקום %s בבילד השבוע' % d['rank'] if d.get('rank') else 'הבחירה שלכם'
            side = 'סרטי השבוע' if movie else 'סדרות השבוע'
            meta = join(d.get('year'), '  /  '.join(d.get('genres', [])[:3]),
                        '%d דקות' % (d['duration']//60) if d.get('duration') else '',
                        d.get('state'))
            other = 'סדרות' if movie else 'סרטים'
            buttons = [play, 'המסע המלא', 'איפה ראיתי אותו?', other if self.u.count(5021 if movie else 5011) else 'חיפוש מסע']
        return heading, accent, title, meta, text, side, color, buttons

    def paint(self):
        if not self.active():
            self.closed = True
            self.close()
            return
        self.start = max(0, min(self.index, max(self.start, self.index-SLOTS+1)))
        d, put, clean = self.items[self.index], self.put, self.u.clean
        heading, accent, title, meta, text, side, color, self.buttons = self.describe(d)
        put('mode', self.mode)
        put('rank', d.get('rank') if self.mode == 'home' else '')
        put('logo', d.get('logo') if self.mode == 'home' else '')
        rt = d.get('rt', {})
        sites = ('tmdb','imdb','trakt','meta','tomato','popcorn','letterboxd')
        count = sum(bool(rt.get(site)) for site in sites)
        put('scores46', '1' if count else '')
        for site in sites+('avg','meta_tone','tomato_state','popcorn_state'):
            put('rt.'+site, rt.get(site) if site != 'avg' or count>1 else '')
        if self.mode == 'home' and d.get('duration') and d['kind'] == 'movie':
            put('endtime', 'מתחילים עכשיו, מסיימים ב־'+time.strftime('%H:%M', time.localtime(time.time()+d['duration'])))
        else:
            put('endtime', '')
        if self.mode == 'covers':
            path = self.library.path(d['number'], self.library.order(d['number'], self.pref))
            put('first', clean(path[0]['title']).replace(': ', ':[CR]', 1))
        if self.mode == 'route':
            done = sum(x['done'] for x in self.items)
            put('pace', 'היסטוריה מוסתרת' if self.history.private else 'ההתקדמות שלכם')
            put('progress51', '—' if self.history.private else '%d%%' % (done*100//len(self.items)))
            first = mem.following(self.items)
            put('checkpoint', 'הפרטים מוסתרים' if self.history.private else 'ראיתם הכול' if first is None
                else fit33('הבא  ·  '+clean(self.items[first]['title']), 1320, 2))
            pixels = max(1, round(260*done/len(self.items)))
            meter = self.getControl(4481)
            meter.setPosition(297-pixels, 335)
            meter.setWidth(pixels)
            put('begun', '1' if done else '')
        put('heading', fit33(clean(heading), 3930))
        put('accent', fit33(clean(accent), 3910))
        put('headline', fit33(clean(title), 1860, 2))
        put('meta', short(clean(meta)))
        put('body', clean(text))
        put('side', side)
        put('ink', 'FFF6CF8B')
        put('portrait', d['poster'] if self.mode == 'cast' else self.context[0]['poster'] if self.mode == 'works' else '')
        safe = self.items[0].get('bg', '') if self.mode == 'route' else ''
        put('scene', safe if self.hidden(self.index) else d.get('bg'))
        gone = self.hidden(self.index)
        about(put, dict(d, bg=safe if gone else d.get('bg'), title=clean(title), poster='' if gone else d.get('poster')),
              [dict(self.items[k], title=clean(self.items[k]['title'])) for k in (self.index+1, self.index-1, self.index+2) if 0 <= k < len(self.items) and not self.hidden(k)])
        put('counter', '%02d   /   %02d' % (self.number(self.index), max(len(self.items), self.number(len(self.items)-1))))
        put('status', 'מידע מקומי' if self.offline else 'TMDB')
        if self.button is not None:
            hint = 'אישור לבחירה   ·   למטה לכרזות'
        elif self.mode == 'covers':
            hint = 'אישור לפתיחת המסע   ·   למעלה לבחירה ולחיפוש'
        elif self.mode == 'route':
            hint = 'אישור ל'+self.buttons[0].lstrip('ל')+'   ·   למעלה לאפשרויות המסע'
        elif self.mode == 'cast':
            hint = 'אישור לכל התפקידים   ·   למעלה לבחירת שחקן'
        else:
            hint = 'ימינה ושמאלה לדפדוף   ·   למעלה לאפשרויות   ·   אישור לבחירה'
        put('nav', hint)
        for n in range(5):
            put('action'+str(n), self.buttons[n] if n<len(self.buttons) else '')
            put('focus'+str(n), '1' if n == self.button else '')
        for n in range(SLOTS):
            j = self.start+n
            key = str(n)
            item = self.items[j] if j<len(self.items) else None
            put('show'+key, '1' if item else '')
            if not item:
                continue
            hidden = self.hidden(j)
            put('sealed'+key, '1' if hidden else '')
            put('image'+key, '' if hidden else item.get('poster'))
            put('label'+key, ('עונה' if item.get('season') and not item.get('episode') else 'פרק' if item.get('episode') else 'סרט')+' בהמשך' if hidden else fit33(clean(item['title']), 946, 2))
            put('number'+key, '%02d' % self.number(j))
            put('year'+key, item.get('aired',item.get('year')) if self.mode == 'route' and not hidden else '')
            tag = ''
            if self.mode == 'route':
                tag = item['state'] or ('הבא' if not self.history.private and j == mem.following(self.items) else '')
                if item.get('season') and not hidden:
                    tag = ('עונה %d' % item['season']) + (('  ·  פרק %d' % item['episode']) if item.get('episode') else '')
                    if item['done']:
                        tag = ('נצפה  ·  פרק %d' % item['episode'] if item.get('episode') else 'נצפה  ·  עונה %d' % item['season'])
                    elif item['seen']:
                        tag = ('התחלתם  ·  פרק %d' % item['episode'] if item.get('episode') else item['state'])
            elif self.mode == 'covers':
                tag = ('ראיתם %d מתוך %d' % (item['complete'],item['length']) if item['complete']
                       else self.kinds(item))
            elif self.mode == 'home':
                tag = item.get('state', '')
            elif self.mode == 'works':
                tag = item['state'] or item.get('year')
            put('tag'+key, tag)
            put('picked'+key, '1' if j == self.index else '')
            put('active'+key, '1' if j == self.index and self.button is None else '')
        put('ready', '1')

    def fetch(self, key, fn, caption='רגע, מחפשים'):
        if key not in self.cache:
            import catalog22
            import expand43
            def read(valid):
                provider = catalog22.provider(self.u)
                return fn(provider) if valid() else []
            result = expand43.fetch(self, caption, read)
            if result:
                if len(self.cache)>=10:
                    self.cache.pop(next(iter(self.cache)))
                self.cache[key] = result
            return result
        return self.cache[key]

    def cast(self, item):
        actors = self.fetch(mem.identity(item), lambda read:mem.people(read, item))
        if not self.active():
            return
        local = not actors
        actors = actors or mem.local_cast(self.u, item)
        if not actors:
            return self.u.note('אין כרגע פרטים על השחקנים')
        face = item.get('selected_actor')
        selected = mem.actor_index(actors,*face) if face else None
        self.view('cast', actors, index=selected or 0, context=item, push=self.mode != 'opening')
        self.offline = local
        self.paint()
        if selected is not None and self.active():
            self.works(actors[selected])

    def works(self, d):
        if d['person']:
            works = self.fetch(('works',d['person'],mem.identity(self.context)), lambda read:mem.filmography(read, d, self.context, self.history))
        else:
            works = []
        if not self.active():
            return
        local = not works
        works = works or mem.offline_works(self.u, self.context, d, self.history)
        if not works:
            return self.u.note('לא מצאנו עוד סרטים או סדרות')
        self.view('works', works, context=(d, works))
        self.offline = local
        self.paint()

    def locate(self):
        query = xbmcgui.Dialog().input('שם סרט, סדרה או עולם')
        if not self.active() or not query.strip():
            return
        q = query.strip().casefold()
        found = []
        for i, route in enumerate(self.library.routes):
            if q in route[0].casefold() or any(q in str(self.library.records[t].get(k, '')).casefold()
                    for t in route[3].split() for k in ('title', 'original')):
                found.append(i)
        if found:
            choice = xbmcgui.Dialog().select('מסעות תואמים',
                [self.library.routes[i][0] for i in found]+['לחפש עוד'])
            if choice < 0:
                return
            if choice < len(found):
                return self.path(found[choice])
        results = self.fetch(('search',q), lambda read:mem.search(read, q), 'חיפוש לפי שם')
        if not results:
            return self.u.note('לא מצאנו סרט או סדרה בשם הזה')
        choice = xbmcgui.Dialog().select('למה התכוונתם?', [join(self.u.clean(x['title']),x['year']) for x in results])
        if choice >= 0 and self.active():
            self.resolve(results[choice])

    def resolve(self, d):
        indices = [i for i in range(len(self.library.routes))
                   if any(mem.identity(x) == mem.identity(d) for x in self.library.path(i))]
        if len(indices)>1:
            pick = xbmcgui.Dialog().select('הוא מופיע בכמה מסעות', [self.library.routes[i][0] for i in indices])
            if pick < 0:
                return
            return self.path(indices[pick])
        if indices:
            return self.path(indices[0])
        lookup = mem.online_collection if d['kind']=='movie' else mem.online_seasons
        result = self.fetch(('catalog',mem.identity(d)), lambda read:lookup(read,d['num']), 'חיפוש מסע')
        if result and self.active():
            return self.path(self.library.attach(result, self.history))
        self.u.note('עוד אין לזה מסע')
        if self.mode != 'covers':
            self.view('covers', self.library.covers(self.pref))

    def jump(self):
        lines = []
        for j, x in enumerate(self.items):
            detail = 'מוסתר' if self.hidden(j) else join(self.u.clean(x['title']),locator(x),x['state'])
            lines.append('%02d   ·   %s' % (j+1, detail))
        first = mem.following(self.items) or 0
        label = 'חזרה להתחלה' if all(x['done'] for x in self.items) else 'להמשיך למספר %d' % (first+1)
        j = xbmcgui.Dialog().select('לאן ממשיכים?', [label]+lines)
        if j >= 0:
            self.index, self.button = (j-1 if j else first), None
            self.paint()

    def pick(self, n=0):
        if not self.active():
            return
        d, mode = self.items[self.index], self.mode
        label = self.buttons[n]
        if label in ('לבחור מסע', 'בחירת שחקן'):
            i = xbmcgui.Dialog().select(label, [self.u.clean(v['title']) for v in self.items], preselect=self.index)
            if i < 0:
                return
            self.index, self.button = i, None
        elif mode == 'covers':
            return self.locate() if n==2 else self.path(d['number'])
        elif mode == 'cast':
            return self.works(d)
        elif mode == 'works' and label == 'חזרה לשחקנים':
            return self.back()
        elif mode == 'works' and n:
            all_items = self.context[1]
            self.items = [x for x in all_items if x['seen']] if self.items is all_items else all_items
            self.start = self.index = 0
            self.button = None
        elif mode == 'home' and n == 2:
            return self.cast(d)
        elif mode == 'home' and n == 3:
            if label == 'חיפוש מסע':
                return self.locate()
            values = home(self.u, 'tvshow' if d['kind']=='movie' else 'movie')
            if not values:
                return self.u.note('השורה עוד נטענת, נסו שוב עוד רגע')
            return self.view('home', values, push=False)
        elif mode == 'home' and n == 1:
            return self.view('covers', self.library.covers(self.pref), self.library.find(d) or 0)
        elif mode == 'route' and n == 4:
            if self.stack and self.stack[-1][0]=='covers':
                return self.back()
            return self.view('covers', self.library.covers(self.pref), self.context[0], push=False)
        elif mode == 'route' and n == 1:
            if len(self.library.options(self.context[0])) == 1:
                self.index, self.button = mem.following(self.items) or 0, None
            else:
                return self.jump()
        elif mode == 'route' and n == 2:
            i, current = self.context
            options = self.library.options(i)
            if len(options) == 1:
                return self.jump()
            choice = xbmcgui.Dialog().select('סדר צפייה  ·  '+self.library.routes[i][0],
                [MODES[j]+('  ·  המלצה' if j in (1, 2) else '') for j in options], preselect=options.index(current))
            if choice < 0:
                return
            if i < self.library.fixed:
                self.pref[str(i)] = options[choice]
                self.persist()
            return self.path(i, options[choice], push=False)
        elif mode == 'route' and n == 3:
            self.mask = self.pref['mask'] = not self.mask
            if self.mask:
                self.items = self.library.path(*self.context)
            self.persist()
        elif self.hidden(self.index):
            self.items = list(self.items)
            self.items[self.index] = dict(d, revealed=True)
            self.button = None
        elif not self.playing and self.active():
            self.choice = d
            self.closed = True
            self.close()
            return
        self.paint()

    def hold(self, action):
        if not self.active() or self.playing or self.mode in ('cast', 'covers'):
            return
        n = held_slot(self, action, 4600, min(SLOTS, len(self.items)-self.start), self.index-self.start)
        if n >= 0 and not self.hidden(self.start+n):
            media_menu(self.u, self.items[self.start+n], None)

    def onAction(self, action):
        k, y = media_key(self, action)
        if not k:
            return
        if not self.active():
            self.closed = True
            self.close()
            return
        if k in (9, 10, 92, 216):
            return self.back()
        if k in (1, 2, 5, 6):
            step = {1:1, 2:-1, 5:-SLOTS, 6:SLOTS}[k]
            if y is not None and y >= 0:
                self.button = None
            if self.button is None:
                self.index = max(0, min(len(self.items)-1, self.index+step))
            else:
                self.button = (self.button+step) % len(self.buttons)
        elif k in (3, 4):
            self.button = 0 if k == 3 else None
        elif k == 7:
            return self.pick(self.button or 0)
        elif k == 11 and self.mode == 'covers':
            return self.locate()
        elif k == 11 and self.mode == 'route':
            return self.jump()
        elif k == 11 and self.mode == 'home':
            return self.cast(self.items[self.index])
        else:
            return
        self.paint()

    def onClick(self, k):
        if (getattr(self, '_drag44', None) and self._drag44.active) or time.monotonic() < getattr(self, '_guard44', 0):
            return
        if not self.active():
            self.closed = True
            self.close()
            return
        if k == 4550:
            return self.back()
        if 4500 <= k < 4500+len(self.buttons):
            return self.pick(k-4500)
        if 4600 <= k < 4600+min(SLOTS, len(self.items)-self.start):
            j = self.start+k-4600
            if self.index == j and self.button is None:
                return self.pick()
            self.index, self.button = j, None
            self.paint()


def launch(u, d):
    import engine43
    import xbmc
    if not u.allowed():
        return
    if not d.get('season'):
        return u.open_item(d)
    engine = engine43.preferred(u)
    cmd = mem.season_route(d, engine)
    if not cmd:
        return u.note('אי אפשר לפתוח כרגע את העונה')
    u.call(cmd)
    target = d.get('episode') or d.get('next_ep')
    if not target:
        return
    # Only reposition the matching season once; never start an episode implicitly.
    for _ in range(60):
        xbmc.sleep(100)
        if not u.allowed() or u.mon.abortRequested():
            return
        if not u.vis('Window.IsActive(Videos)') or u.vis('Container.IsUpdating'):
            continue
        from urllib.parse import urlsplit, parse_qs
        folder = urlsplit(u.get('Container.FolderPath'))
        params = parse_qs(folder.query)
        if (folder.netloc != 'plugin.video.'+engine.lower() or
                params.get('tmdb' if engine == 'Umbrella' else 'tmdb_id') != [d['num']] or
                params.get('season') != [str(d['season'])]):
            continue
        count = min(100, u.seconds(u.get('Container.NumItems'))+1)
        control = xbmcgui.Window(xbmcgui.getCurrentWindowId()).getFocusId()
        if not count or control <= 0:
            continue
        for j in range(count):
            label = 'Container(%d).ListItemAbsolute(%d).' % (control, j)
            if u.get(label+'Episode') == str(target) and u.get(label+'Season') == str(d['season']):
                if u.get('Container.FolderPath') == folder.geturl() and u.allowed():
                    u.call('SetFocus(%d,%d,absolute)' % (control, j))
                return
        if count > 2:
            return


def show(u, kind):
    if not u.allowed():
        return
    face = kind in ('face0','face1','face2')
    via_info, playing = face or kind in ('info', 'trip'), kind == 'player'
    if playing or via_info:
        item = source(u, playing)
        if not item:
            if (kind == 'info' or face) and u.get('ListItem.DBType') in ('movie','tvshow'):
                return u.run_cast()
            return u.note('לא הצלחנו לזהות מה זה')
        if face:
            prefix = u.prefix(50,int(kind[-1]))
            item['selected_actor'] = (u.clean(u.get(prefix+'Label')),u.get(prefix+'Art(thumb)'))
        mode, items = ('trip' if kind == 'trip' else 'opening'), [item]
    else:
        items = home(u, kind) if kind in ('movie', 'tvshow') else []
        mode = 'home' if items else 'find' if kind == 'find' else 'covers'
    win = Cinema('OnyxCinema51.xml', u.tr('special://skin/'), 'Default', '1080i')
    win.setup(u, mode, items, playing)
    win.doModal()
    choice = win.choice
    del win
    if choice and u.allowed() and not playing:
        if via_info:
            import xbmc
            if not xbmcgui.Dialog().yesno('המסע המלא' if kind=='trip' else 'איפה ראיתי אותו?', 'לפתוח את '+u.clean(choice['title'])+'?'):
                return
            u.call('Dialog.Close(movieinformation)')
            xbmc.sleep(340)
            if xbmcgui.getCurrentWindowDialogId() == 12003:
                return
        launch(u, choice)
