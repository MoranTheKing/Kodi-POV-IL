# -*- coding: utf-8 -*-
"""What the endless picture can do. RunScript(special://skin/scripts/inf62.py,<action>[,movie|tvshow])
    dive     a film for tonight, at the end of a dive from picture to picture
    duel     five choices between two pictures, and then the same dive to what they add up to
    guess    three pictures a day that uncover themselves; the same three for everybody
    mosaic   everything this profile has watched, as pictures that build themselves
    puzzle   a picture from the children's own rows, cut into twelve
    rest     nobody has touched the remote for a while: the time, behind whoever the films are about
Everything is worked out on the device, from what the profile already keeps there. Nothing is sent anywhere."""
import datetime, json, os, random, re, sys, threading, time
from urllib.parse import quote
import xbmc, xbmcgui, xbmcvfs
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wait62              # (which press this is, before anything that takes time)
import deep62
import dive62
import living60 as L
from five_about import about
u, get, vis = L.u, L.get, L.vis
home = xbmcgui.Window(10000)
SLOW = max(1, int(home.getProperty('inf.slow') or 1))
STORE = u.store / 'inf62.json'
BACK = (9, 10, 92, 216)


def calm():
    return vis('Skin.HasSetting(Onyx2LowMotion)') or bool(u.p('studio.eco'))


def noted(t):
    xbmc.log('[Onyx] ' + t, xbmc.LOGINFO)


def warm(urls, limit=2.6):
    """Bring the pictures to the device before they are shown: Kodi keeps whatever is read through image://."""
    def one(a):
        try:
            f = xbmcvfs.File('image://' + quote(a, safe='') + '/')
            f.readBytes(64)
            f.close()
        except Exception:
            pass
    jobs = [threading.Thread(target=one, args=(a,), daemon=True) for a in dict.fromkeys(urls) if a.startswith('http')]
    for j in jobs:
        j.start()
    until = time.monotonic() + limit
    for j in jobs:
        j.join(max(0, until - time.monotonic()))


def light(url):
    """The colour of a picture, as the stage knows it."""
    if not hasattr(light, 'about'):
        light.about = {} if xbmc.getCondVisibility('Skin.HasSetting(StudioNoTint)') else deep62.known()
    r = light.about.get(deep62.stem(url or ''))
    return 'FF' + r[3:9] if r else deep62.GOLD


def somebody(url):
    light(url)
    r = light.about.get(deep62.stem(url or ''))
    return bool(r and r[2] == '1')


def stands(url):
    """How well somebody can step out of a picture: 2 = with room beside them for the words, 1 = in the middle, 0 = nobody."""
    light(url)
    r = light.about.get(deep62.stem(url or ''))
    return 0 if not r or r[2] != '1' else 1 if r[0] == 'C' else 2


def star(n, page, part):
    """The picture of a mosaic: the best loved of its titles that somebody can step out of. Once chosen it stays, however the mosaic grows."""
    kept = u.load(STORE, 400000).get('stars') or {}
    key = '%d:%d' % (n, page)
    was = next((d for d in part if d['num'] == kept.get(key)), None)
    if was:
        return was
    best = max(part[:12], key=lambda d: d['worth'] + 1.5 * stands(d['big']))
    keep(stars=dict(kept, **{key: best['num']}))
    return best


def soon(urls):
    home.setProperty('d.ask', '\n'.join(a for a in urls if a))


def keep(**changes):
    d = u.load(STORE, 400000)
    d.update(changes)
    u.save(STORE, d)
    return d


def show(cls, name, *setup):
    w = cls(name + '.xml', u.tr('special://skin/'), 'Default', '1080i')
    w.setup(*setup)
    w.doModal()
    out = w.result
    del w
    return out


class Window(xbmcgui.WindowXMLDialog):
    result, gone = None, False

    def put(self, **k):
        for a, v in k.items():
            self.setProperty(a, str(v) if v not in (None, False) else '')

    def film(self, d, others=(), name=''):
        """Which film the window is about, for the world of the giants (five5.py)."""
        about(self.setProperty, d, others, name)

    def drawn(self, d, seconds=9):
        """Until whoever is in it stands there (drawn once, then kept)."""
        want, end = '%s\u00a6%s' % (' '.join(d['title'].split()), d['bg']), time.monotonic() + seconds * SLOW
        while time.monotonic() < end and not self.gone and not u.mon.abortRequested():
            if home.getProperty('five.gfor') == want and home.getProperty('five.gb'):
                return True
            xbmc.sleep(60)
        return False

    def wait(self, seconds):
        """Sleeps in small steps; False as soon as the window is gone."""
        end = time.monotonic() + seconds * SLOW
        while time.monotonic() < end:
            if self.gone or u.mon.abortRequested():
                return False
            xbmc.sleep(30)
        return not self.gone

    def leave(self, result=None):
        self.result, self.gone = result, True
        self.close()

    def onAction(self, action):
        if action.getId() in BACK:
            self.leave()

    def start(self, job, *a):
        def run():
            try:
                job(*a)
            except RuntimeError:        # the window was closed under it
                pass
        threading.Thread(target=run, daemon=True).start()

    def focus(self, i, tries=40):
        for _ in range(tries):
            if self.gone:
                return
            if vis('Control.IsVisible(%d)' % i):
                break
            xbmc.sleep(25)
        self.setFocusId(i)


# ------------------------------------------------------------------ the pool both ways of choosing draw from
def readable(d):
    """The same for a film that comes from the home screen's rows: by the name the add-on keeps for it."""
    return L.named(d) or L.named(L.stored([d['num']]).get((d['kind'], str(d['num']))) or {})


def pool(kind):
    out = deep62.better([d for d in u.picks(u.catalog(kind) + L.shelf(kind), L.taste()) if str(d.get('bg') or '').startswith('http') and d.get('poster')])
    return [d for d in (dict(d, title=readable(d)) for d in out[:90]) if d['title']][:80]


class Dive(Window):
    """A film by surprise. In the film on the screen hangs a window with another one, and in that one the next: the camera flies through them to the one that was chosen (dive62.py, fly62.py)."""
    def setup(self, kind, items, ranked=None, path=()):
        self.kind, self.items, self.ranked, self.path = kind, items, list(ranked or []), list(path)
        self.used, self.turn, self.last, self.flight = set(), 0, None, None
        self.skip = threading.Event()
        light('')
        if not dive62.still() and (dive62.loaded() or not self.path):           # the window opens on what is on the screen now
            self.flight = self.fly(self.path[-1]) if self.path else dive62.begin(self.put, light.about, noted, kind, home.getProperty('d.for'), dive62.LONG[0])

    def fly(self, p):
        f = dive62.Flight(self.put, light.about, noted)
        f.first(p)
        return f

    def onInit(self):
        if not self.turn:
            name = 'סרטים' if self.kind == 'movie' else 'סדרות'
            self.put(head='זה או זה?' if self.ranked else 'תפתיעו אותי', sub='לפי מה שבחרתם' if self.ranked else 'נבחר מתוך %d %s שעוד לא ראיתם' % (len(self.items), name), more='עוד אחד כזה' if self.ranked else 'לא זה, עוד אחד')
            self.go()

    def choose(self):
        if self.ranked:
            left = [d for d in self.ranked if d['num'] not in self.used] or self.ranked
            d = left[0]
        else:
            seen = [deep62.stem(home.getProperty('d.for') or '')] + (self.flight.seen if self.flight else [])          # (not one the flight passes on its way)
            left = [d for d in self.items if d['num'] not in self.used and deep62.stem(d['bg']) not in seen] or self.items
            d = random.SystemRandom().choices(left, [(1.0 if somebody(d['bg']) else .35) / (i + 3) for i, d in enumerate(left)])[0]
        self.used.add(d['num'])
        return d

    def go(self):
        self.turn += 1
        self.skip.clear()
        self.pick = self.choose()
        self.start(self.fall, self.turn, self.pick)

    def through(self, d):
        """The films it passes on the way: the ones that were chosen, or some of those it chose from, and rather those somebody steps out of."""
        others = [x['bg'] for x in self.items if x['num'] != d['num'] and x is not self.last]
        random.shuffle(others)
        way = self.path[:-1] + sorted(others, key=lambda b: not somebody(b))[:12]
        self.path = []
        return [b for b in way if b != d['bg']]

    def fall(self, turn, d):
        self.setFocusId(6155)
        soon([d['bg']])
        ended, told = lambda: self.gone or turn != self.turn, {}
        about = threading.Thread(target=lambda: told.update(self.facts(d)), daemon=True)
        about.start()
        flight, self.flight = self.flight, None
        if self.last and not dive62.still() and dive62.loaded():        # the one that is on the screen stays there until its window can be flown out of
            flight = self.fly(self.last['bg'])
            self.wait(.12)
        way = self.through(d)
        if ended():
            return
        self.put(done='', roll='')
        try:
            ready = bool(flight) and flight.rest(way, d['bg'], gone=lambda: ended() or self.skip.is_set())
        except Exception as e:              # (whatever it was: what has been chosen is shown without a flight)
            ready = noted('no flight: ' + type(e).__name__)
        if not ready:
            warm([d['bg']])
        about.join(2)
        self.put(now=d['bg'], **told)
        self.film(d)
        if ready and self.wait(flight.settle()) and not ended():
            self.put(roll=1)
            dive62.watched(dive62.LONG[1], lambda: ended() or self.skip.is_set())
            end = time.monotonic() + dive62.LONG[1] * SLOW
            while time.monotonic() < end and not self.skip.is_set() and not self.gone:
                xbmc.sleep(30)
        if ended():
            return
        self.last = d
        self.put(done=1)
        self.focus(6150)
        if flight and self.wait(.4) and not ended():
            flight.clear()
            self.put(roll='')

    def facts(self, d):
        r, own = L.measured(d['kind'], d['num'], dict(genre=' / '.join(d['genres']), rating=d['rating']))
        long = d.get('duration') or 0
        facts = [d.get('year'), L.spelled('  /  '.join(d['genres'][:2])), L.minutes(long) if long else '']
        logo = str(own.get('clearlogo') or '')
        return dict(bg=d['bg'], logo=logo if logo.startswith('http') else '', title=d['title'], meta='   ·   '.join(str(x) for x in facts if x), plot=str(own.get('plot') or '')[:420],
                    match='%d%% התאמה' % r[0] if r else '', till='מתחילים עכשיו, מסיימים ב־' + L.clock(time.time() + long) if long and d['kind'] == 'movie' else '', why=d.get('chosen') or L.spelled(r[1] if r else d.get('reason') or ''), go='לפרקים' if d['kind'] == 'tvshow' else 'ניגון')

    def onAction(self, action):
        if action.getId() in (511, 521) and self.getProperty('done'):     # a finger drawn to a side: not this one, another
            return self.go()
        Window.onAction(self, action)

    def onClick(self, control):
        if control in (6155, 6156):
            self.skip.set()
        elif control == 6152:
            self.leave()
        elif self.getProperty('done') and control == 6151:
            self.go()
        elif self.getProperty('done') and control == 6150:
            self.leave(self.pick)


def ready(kind, least=8):
    if kind not in ('movie', 'tvshow') or not u.allowed() or not vis('Window.IsActive(home)'):
        return
    items = pool(kind)
    if len(items) < least:
        u.note('הבית עוד נטען, נסו שוב בעוד רגע')
        return
    return items


def dive(kind='movie'):
    items = ready(kind)
    d = items and show(Dive, 'InfDive', kind, items[:60])
    if d and u.allowed():
        u.open_item(d)


# ------------------------------------------------------------------ this or that
def traits(d, known):
    """What a choice says: its genres first, then its decade, its length and its people."""
    m = known.get((d['kind'], d['num'])) or {}
    t = {('g', g): 1.0 for g in d['genres'][:3]}
    if str(d.get('year') or '').isdigit():
        t[('y', int(d['year']) // 10)] = .45
    if d.get('duration'):
        t[('l', 0 if d['duration'] < 6000 else 1 if d['duration'] < 7800 else 2)] = .3
    for c in (m.get('cast') or [])[:3]:
        if isinstance(c, dict) and c.get('name'):
            t[('c', c['name'])] = .35
    return t


def close(a, b):
    return sum(min(v, b[k]) for k, v in a.items() if k in b) / max(1.0, (sum(a.values()) * sum(b.values())) ** .5)


class Duel(Window):
    ROUNDS = 5

    def setup(self, items):
        known = L.stored([d['num'] for d in items])
        self.items = items
        self.t = {d['num']: traits(d, known) for d in items}
        self.score = {d['num']: .5 / (i + 2) for i, d in enumerate(items)}
        self.seen, self.liked, self.round, self.open_, self.said = set(), [], 0, False, {}
        self.pair = self.following = None

    def onInit(self):
        if self.pair is None:
            self.put(round=0)
            self.pair = self.next()
            self.start(self.present)

    def next(self):
        """Two that the viewer may well like, as unlike each other as can be."""
        left = [d for d in self.items if d['num'] not in self.seen]
        if len(left) < 2:
            self.seen = {d['num'] for d in self.liked}
            left = [d for d in self.items if d['num'] not in self.seen]
        left.sort(key=lambda d: -self.score[d['num']] - random.random() * .06)
        a = left[0]
        b = max(left[1:24], key=lambda d: self.score[d['num']] * .8 - close(self.t[a['num']], self.t[d['num']]) + random.random() * .12)
        self.seen.update((a['num'], b['num']))
        return (a, b) if random.random() < .5 else (b, a)

    def present(self):
        soon([d['bg'] for d in self.pair])
        warm([d['bg'] for d in self.pair])
        for s, d in zip('ab', self.pair):
            self.put(**{s + '_bg': d['bg'], s + '_col': light(d['bg']), s + '_title': d['title'], s + '_two': '1' if deep62.long(d['title'], 68) > 820 else '', s + '_meta': '   ·   '.join(x for x in (str(d.get('year') or ''), L.spelled('  /  '.join(d['genres'][:2]))) if x)})
        self.put(pick='', fivep2=self.pair[1]['bg'], fiveq2=self.pair[1].get('poster'))
        self.film(self.pair[0], [self.pair[1]])
        if self.wait(.08):
            self.put(on=1)
            self.open_ = True

    def choose(self, n):
        a, b = self.pair[n], self.pair[1 - n]
        self.open_ = False
        self.liked.append(a)
        for d in self.items:
            t = self.t[d['num']]
            self.score[d['num']] += close(t, self.t[a['num']]) - .55 * close(t, self.t[b['num']])
        for g in a['genres'][:2]:
            self.said[g] = self.said.get(g, 0) + 1
        self.round += 1
        top = sorted(self.said, key=lambda g: -self.said[g])[:3]
        self.put(pick='ab'[n], round=self.round, tags='אתם בעניין של  ' + L.spelled('  ·  '.join(top)))
        self.start(self.after)

    def after(self):
        if self.round < self.ROUNDS:
            self.pair = self.next()
            t = threading.Thread(target=warm, args=([d['bg'] for d in self.pair],), daemon=True)
            t.start()
        if not self.wait(.86):
            return
        if self.round >= self.ROUNDS:
            return self.leave(self.verdict())
        self.put(on='')
        if self.wait(.2):
            self.present()

    def verdict(self):
        """Best first. A film that was itself chosen may win, but it has to beat what the five choices point to together."""
        lost = self.seen - {d['num'] for d in self.liked}
        order = sorted((d for d in self.items if d['num'] not in lost), key=lambda d: -self.score[d['num']])
        out = []
        for d in order[:12]:
            hit = [g for g in d['genres'][:3] if self.said.get(g)]
            n = max([self.said[g] for g in hit] or [0])
            why = 'בחרתם %s %s' % (L.spelled(hit[0]), {1: 'פעם אחת', 2: 'פעמיים'}.get(n, '%d פעמים' % n)) if hit else 'הכי קרוב למה שבחרתם'
            if hit:
                hit.sort(key=lambda g: -self.said[g])
                n = self.said[hit[0]]
                why = 'בחרתם %s %s' % (L.spelled(hit[0]), {1: 'פעם אחת', 2: 'פעמיים'}.get(n, '%d פעמים' % n)) + (', וגם ' + L.spelled(hit[1]) if len(hit) > 1 else '')
            out.append(dict(d, chosen=why))
        return out, [d['bg'] for d in self.liked]

    def onClick(self, control):
        if not self.open_:
            return
        if control in (6201, 6202):
            self.choose(control - 6201)
        elif control == 6203:
            self.open_ = False
            self.start(self.other)

    def other(self):
        for d in self.pair:
            for x in self.items:
                self.score[x['num']] -= .3 * close(self.t[x['num']], self.t[d['num']])
        self.pair = self.next()
        self.put(on='')
        if self.wait(.2):
            self.present()
            self.setFocusId(6201)


def duel(kind='movie'):
    items = ready(kind, 14)
    got = items and show(Duel, 'InfDuel', items)
    if not got:
        return
    ranked, path = got
    d = show(Dive, 'InfDive', kind, items, ranked, path)
    if d and u.allowed():
        u.open_item(d)


# ------------------------------------------------------------------ guess the film
def table():
    """The films of the game; only those whose picture has somebody to be guessed."""
    if not hasattr(table, 'films'):
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'guess62.json'), encoding='utf8') as f:
                about = deep62.known()
                table.films = [x for x in json.load(f) if (about.get(deep62.stem(x[3])) or 'C00')[2] == '1']
        except (OSError, ValueError):
            table.films = []
    return table.films


def today():
    return datetime.date.today().toordinal()


def riddles(day, count=3):
    """The same three for everybody on the same day, and none twice until all have been used."""
    all_ = table()
    if len(all_) < 12:
        return []
    per = len(all_) // count
    lap, at = divmod(day, per)
    order = sorted(range(len(all_)), key=lambda i: (hash_(i * 7919 + lap * 104729)))
    return [all_[i] for i in order[at * count:at * count + count]]


def hash_(n):
    n = (n ^ (n >> 15)) * 0x2c1b3c6d & 0xffffffff
    n = (n ^ (n >> 12)) * 0x297a2d39 & 0xffffffff
    return n ^ (n >> 15)


def there(films, day=None, seconds=4):
    """The films, once their outlines are on the device; what is missing is asked for first. Without an outline there is nothing to guess."""
    here = lambda f: deep62.where(deep62.stem(f[3]))
    if deep62.SHELF and not all(map(here, films)):
        soon([IMG + f[3] for f in films])
        start, told = time.monotonic(), False
        while time.monotonic() < start + seconds and not all(map(here, films)):
            if not told and time.monotonic() > start + .9:
                told = True
                u.note('רגע, מכינים את החידה')
            xbmc.sleep(40)
    if all(map(here, films)):
        return films
    # the shelf cannot be reached: three that came with the skin, and on one day the same three for everybody
    own = [f for f in table() if os.path.exists(os.path.join(deep62.FILMS, deep62.stem(f[3]) + '.png'))]
    return (random.Random(day * 7919) if day else random.SystemRandom()).sample(own, 3) if len(own) > 2 else []


def answers(film, day):
    """Three wrong answers that could be right: alike in kind, and of about the same time."""
    r = random.Random(day * 1000003 + film[0])
    near = sorted((f for f in table() if f[0] != film[0] and f[1] != film[1]), key=lambda f: -len(set(f[4]) & set(film[4])) + abs(f[2] - film[2]) / 14.0 + r.random() * 1.6)[:3]
    out = [film] + near
    r.shuffle(out)
    return out


class Guess(Window):
    STEP, FULL = 1.55, 16

    def setup(self, day, films, daily):
        self.day, self.films, self.daily, self.at, self.n = day, films, daily, -1, 0
        self.gains, self.total, self.open_, self.bad = [], 0, False, 0

    def onInit(self):
        if self.at < 0:
            d = u.load(STORE, 400000)
            run = int(d.get('run') or 0)
            self.put(points='0', streak='רצף של %d ימים' % run if run > 1 else '')
            self.at = 0
            self.start(self.play)

    def worth(self):
        return max(100, 1000 - 60 * max(0, self.n - 1) - 250 * self.bad)

    def play(self):
        while self.at < len(self.films):
            f = self.films[self.at]
            self.put(on='', right='', open=0, step='סרט %d מתוך %d' % (self.at + 1, len(self.films)))
            self.options, self.n, self.bad = answers(f, self.day), 0, 0
            for i, o in enumerate(self.options):
                self.put(**{'q%d' % i: o[1], 'x%d' % i: ''})
            self.put(bg=IMG + f[3])
            soon([IMG + f[3]])
            this = dict(title=f[1], bg=IMG + f[3])
            self.film(this, [dict(title=x[1], bg=IMG + x[3]) for x in self.films[self.at + 1:self.at + 2]])
            warm([IMG + f[3]], 5)
            self.drawn(this)
            if not self.wait(.45):
                return
            self.put(on=1)
            self.open_ = True
            self.focus(6301)
            tick = 0
            while self.open_ and self.n < self.FULL:
                self.n += 1
                self.put(open=self.n)
                if not self.hold(self.STEP):
                    return
            while self.open_:               # all of it can be seen: the answer is still the viewer's to give
                if not self.wait(.1):
                    return
            self.put(open=self.FULL)
            if not self.wait(2.7):
                return
            self.at += 1
        self.sum()

    def hold(self, seconds):
        end = time.monotonic() + seconds * SLOW
        while self.open_ and time.monotonic() < end:
            if self.gone or u.mon.abortRequested():
                return False
            xbmc.sleep(30)
        return not self.gone

    def onClick(self, control):
        if 6301 <= control <= 6304 and self.open_:
            i = control - 6301
            if self.getProperty('x%d' % i):
                return
            f = self.films[self.at]
            if self.options[i][0] == f[0]:
                self.open_ = False
                gain = self.worth()
                self.gains.append((gain, self.n, self.bad))
                self.total += gain
                self.put(right=1, answer=f[1], gain='+%d' % gain, points='{:,}'.format(self.total))
            else:
                self.bad += 1
                self.put(**{'x%d' % i: 1})
                if self.bad == 3:           # only the right one is left: no points for that
                    self.open_ = False
                    self.gains.append((0, self.n, 3))
                    self.put(right=1, answer=f[1], gain='לא נורא, בפעם הבאה')
                else:
                    self.setFocusId(next(6301 + k for k in range(4) if not self.getProperty('x%d' % k)))
        elif 6311 <= control <= 6313:
            f = self.films[control - 6311]
            self.leave(dict(num=str(f[0]), kind='movie', title=f[1]))
        elif control == 6322:
            self.leave()
        elif control == 6321:
            self.leave('again')

    def sum(self):
        best = 0
        if self.daily:
            d = u.load(STORE, 400000)
            run = int(d.get('run') or 0) + 1 if int(d.get('day') or 0) == self.day - 1 else 1
            best = max(int(d.get('best') or 0), self.total)
            keep(day=self.day, run=run, best=best, last=self.total)
            home.setProperty('inf.guess', '1')
            line = ['רצף של %d ימים' % run if run > 1 else 'התחלתם רצף חדש', 'השיא שלכם: {:,}'.format(best), 'מחר יהיו כאן שלושה סרטים חדשים']
        else:
            line = ['רק הסיבוב היומי נחשב לרצף ולשיא']
        for i, (f, (g, n, bad)) in enumerate(zip(self.films, self.gains)):
            how = 'ניחשתם מיד!' if n <= 2 and not bad and g else 'ניחשתם אחרי %d שניות' % round(n * self.STEP) if g else 'לא ניחשתם הפעם'
            self.put(**{'s%d' % i: IMG + f[3], 't%d' % i: '%s  ·  %d' % (f[1], f[2]), 'g%d' % i: how, 'n%d' % i: f[0]})
        self.put(day='שלושת הסרטים של היום' if self.daily else 'סיבוב נוסף', total='{:,} נקודות'.format(self.total), line='   ·   '.join(line), on='', sum=1)
        self.focus(6321)


IMG = 'https://image.tmdb.org/t/p/w1280'


def guess(_=None):
    if not u.allowed():
        return
    day = today()
    played = int(u.load(STORE, 400000).get('day') or 0) == day
    films = riddles(day)
    if films and played:
        films = random.SystemRandom().sample(table(), 3)
    films = films and there(films, None if played else day)
    if not films:
        return u.note('משהו לא הסתדר, נסו שוב עוד רגע')
    while True:
        got = show(Guess, 'InfGuess', day if not played else random.randrange(10 ** 6), films, not played)
        if got != 'again':
            break
        played, films = True, there(random.SystemRandom().sample(table(), 3))
        if not films:
            return u.note('משהו לא הסתדר, נסו שוב עוד רגע')
    if got and u.allowed():
        u.open_item(got)


# ------------------------------------------------------------------ the viewer's own mosaic
def album(count):
    """How everything watched falls into pictures: a small one first, then larger ones. -> [(tiles across, first title, titles in it)]"""
    out, at = [], 0
    for n in (4, 6):
        if at >= count and out:
            return out
        out.append((n, at, min(n * n, count - at)))
        at += n * n
    while at < count:
        out.append((8, at, min(64, count - at)))
        at += 64
    return out


class Mosaic(Window):
    def setup(self, items, stats):
        self.items, self.stats, self.pages, self.moving, self.last = items, stats, album(len(items)), False, time.monotonic()
        self.page = len(self.pages) - 1

    def onInit(self):
        if not self.getProperty('stats'):
            self.put(stats=self.stats, swap=1)
            self.start(self.turn, self.page, True)
            self.start(self.idle)

    def panel(self):
        return 6170 + self.pages[self.page][0]

    def turn(self, page, first=False, low=True):
        self.moving = True
        self.put(swap=1)
        if not self.wait(.05 if first else .24):
            return
        self.page = page
        n, at, have = self.pages[page]
        part = self.items[at:at + have]
        big = star(n, page, part)['big']
        self.film(dict(title='הפסיפס שלי', bg=big))
        warm([big], 3)
        cells = []
        for r in range(n):
            line = part[r * n:r * n + n]
            cells += [None] * (n - len(line)) + line[::-1]
        self.cells = cells
        rows = []
        for d in cells:
            i = xbmcgui.ListItem(d['title'] if d else '', offscreen=True)
            if d:
                i.setArt({'tile': d['tile']})
            rows.append(i)
        c = self.getControl(6170 + n)
        c.reset()
        c.addItems(rows)
        w, h = 1920 // n, 1080 // n
        full, rest = divmod(have, n)
        a, b = self.getControl(6181), self.getControl(6182)
        a.setPosition(0, (full + (1 if rest else 0)) * h)
        a.setWidth(1920)
        a.setHeight(max(1, 1080 - (full + (1 if rest else 0)) * h))
        b.setPosition(0, full * h)
        b.setWidth(max(1, (n - rest) * w if rest else 1))
        b.setHeight(h if rest else 1)
        whole = have == n * n
        self.put(size=n, big=big, full=max(1, round(100 * have / (n * n))), count='פסיפס %d' % (page + 1), under='%d סרטים וסדרות שראיתם' % have if whole else '%d מתוך %d. עוד %s והוא מלא' % (have, n * n, 'אחד' if n * n - have == 1 else n * n - have), left='מלא: %d סרטים וסדרות' % have if whole else '%d מתוך %d. עוד %d והוא מלא' % (have, n * n, n * n - have) if n * n - have > 1 else '%d מתוך %d. עוד אחד והוא מלא' % (have, n * n))
        self.setFocusId(6170 + n)
        place = have - 1 if low else 0
        r, k = divmod(place, n)
        c.selectItem(r * n + n - 1 - k)
        xbmc.sleep(120)
        self.put(swap='')
        self.where()
        self.moving = False
        self.last = time.monotonic()
        if first and not self.wait(1.9):
            return
        if first and not whole:
            self.put(calm=1)            # the films melt into the picture they make; any key brings them back
        if whole and page == len(self.pages) - 1 and first:
            done = u.load(STORE, 400000).get('whole') or 0
            if done < page + 1:
                keep(whole=page + 1)
                self.put(calm=1, done='%d סרטים וסדרות שראיתם' % have)
                if self.wait(3.4):
                    self.put(done='')
            else:
                self.put(calm=1)

    def idle(self):
        """Leave it alone for a moment and only the picture stays."""
        while self.wait(.3):
            if not self.moving and not self.getProperty('calm') and time.monotonic() - self.last > 5 * SLOW:
                self.put(calm=1)

    def where(self):
        try:
            d = self.cells[self.getControl(self.panel()).getSelectedPosition()]
        except (AttributeError, IndexError):
            return
        self.put(title=d['title'] if d else 'כאן ייכנס הסרט הבא שתראו', line=d['line'] if d else 'כל סרט וכל סדרה שתראו ייכנסו לפסיפס')

    def onAction(self, action):
        if action.getId() in BACK or not u.allowed():
            return self.leave()
        self.last = time.monotonic()
        if self.getProperty('calm') and not self.getProperty('done'):
            self.put(calm='')
        if action.getId() in (531, 541):        # a finger drawn upwards uncovers what lies below, as the arrow down does
            return self.onFocus(6191 if action.getId() == 531 else 6190)
        if not self.moving and getattr(self, 'cells', None):
            self.where()

    def onFocus(self, control):
        if self.moving or not getattr(self, 'cells', None):
            return
        if control in (6190, 6191):         # off the edge of the picture: the one before it, or the one after it
            page = self.page + (-1 if control == 6190 else 1)
            if 0 <= page < len(self.pages):
                self.start(self.turn, page, False, control == 6190)
            else:
                self.setFocusId(self.panel())

    def onClick(self, control):
        if control == self.panel() and not self.moving:
            d = self.cells[self.getControl(control).getSelectedPosition()]
            if d and (d['kind'] == 'tvshow' or xbmcgui.Dialog().select(d['title'], ['לצפות שוב', 'חזרה לפסיפס']) == 0):
                self.leave(d)


def watched():
    """[(kind, id, first seen)] oldest first: a title keeps its place in the picture for good."""
    first = {}
    for db in ('watched.db', 'traktcache.db', 'mdblcache.db'):
        for kind, num, when in u.rows(u.pov / db, 'SELECT db_type,media_id,MIN(last_played) FROM watched_status GROUP BY db_type,media_id'):
            key = ('movie' if kind == 'movie' else 'tvshow', str(num))
            if key[1].isdigit():
                first[key] = min(first.get(key, '9'), str(when or '9'))
    # seeing a film again writes a new date over the old one: the first date is kept here
    old = u.load(STORE, 400000).get('first') or {}
    now = {'%s:%s' % k: min(w, old.get('%s:%s' % k, '9')) for k, w in first.items()}
    if now != old:
        keep(first=now)
    return sorted(((k, n, now['%s:%s' % (k, n)]) for k, n in first), key=lambda x: (x[2], x[1]))


def pieces():
    seen = watched()
    known = L.stored([n for _, n, _ in seen])
    out, spent = [], 0
    for kind, num, when in seen:
        m = known.get((kind, num)) or {}
        big = L.picture(m.get('fanart'), 'w1280')
        if not m.get('title') or not big:
            continue
        m['title'] = L.named(m) or m['title']
        if kind == 'movie':
            spent += u.seconds(m.get('duration'))
        day = re.match(r'(\d{4})-(\d\d)-(\d\d)', when)
        try:
            worth = float(m.get('rating') or 0) + min(1.5, float(str(m.get('votes') or 0).replace(',', '')) / 12000)
        except ValueError:
            worth = 0
        line = [str(m.get('year') or ''), 'סדרה' if kind == 'tvshow' else 'סרט', 'ראיתם ב־%s.%s.%s' % (day[3], day[2], day[1]) if day else '']
        out.append(dict(kind=kind, num=num, title=u.clean(m['title']), big=big, tile=big.replace('/w1280/', '/w300/'), worth=worth, line='   ·   '.join(x for x in line if x)))
    return out, spent


def mosaic(_=None):
    if not u.allowed():
        return
    items, spent = pieces()
    if not items:
        return u.note('אחרי הסרט הראשון שתסיימו כאן, הפסיפס שלכם יתחיל')
    films = sum(d['kind'] == 'movie' for d in items)
    count = lambda n, one, many: '' if not n else one if n == 1 else '%d %s' % (n, many)
    stats = '   ·   '.join(x for x in (count(films, 'סרט אחד', 'סרטים'), count(len(items) - films, 'סדרה אחת', 'סדרות'), '%d שעות של סרטים' % round(spent / 3600.0) if spent >= 5400 else '') if x)
    d = show(Mosaic, 'InfMosaic', items, stats)
    if d and u.allowed():
        u.open_item(dict(d, title=d['title']))


# ------------------------------------------------------------------ the end of a film
class End(L.Verdict):
    """The question the build already asks, after the film's picture has become whole and taken its place in the mosaic."""
    def onInit(self):
        if self.next or self.gone or self.getProperty('ask'):
            return
        L.Verdict.onInit(self)
        self.setFocusId(6189)
        m = L.stored([self.about['num']]).get(('movie', self.about['num'])) or {}
        self.setProperty('title', L.named(self.about) or L.named(m) or self.about['title'])
        logo = str(m.get('clearlogo') or '')
        self.setProperty('logo', logo if logo.startswith('http') else '')
        about(self.setProperty, dict(title=self.getProperty('title'), bg=self.about.get('bg') or self.getProperty('bg'), poster=self.about.get('poster')))
        threading.Thread(target=self.story, daemon=True).start()

    def idle(self):
        while not self.getProperty('asked'):        # the clock of the question starts when it is asked
            if self.gone or u.mon.waitForAbort(.2):
                return
        L.Verdict.idle(self)

    def pause(self, seconds):
        end = time.monotonic() + seconds * SLOW
        while time.monotonic() < end and not self.gone and not u.mon.abortRequested():
            xbmc.sleep(30)
        return not self.gone

    def story(self):
        try:
            place = self.place()
            if self.getProperty('bg'):
                if not self.pause(2.6 if not calm() else .6):
                    return
            if self.gone:
                return
            self.setProperty('asked', '1')
            for _ in range(40):
                if vis('Control.IsVisible(6180)') or self.gone:
                    break
                xbmc.sleep(25)
            if not self.gone and not self.getProperty('done'):
                self.setFocusId(6180)
            if place and self.pause(.9):
                self.setProperty('land', '1')
        except RuntimeError:            # closed meanwhile
            pass

    def place(self):
        """Where this film goes in the viewer's own picture."""
        try:
            items = pieces()[0]
        except Exception as exc:
            xbmc.log('[Onyx endless] no mosaic: %s' % type(exc).__name__, xbmc.LOGWARNING)
            return False
        num, bg = self.about['num'], self.about.get('bg') or ''
        at = next((i for i, d in enumerate(items) if d['kind'] == 'movie' and d['num'] == num), -1)
        if at < 0:                      # the add-on has not written it down yet
            if not bg:
                return False
            at = len(items)
            items.append(dict(kind='movie', num=num, title=self.about['title'], big=bg, tile=bg, worth=0))
        page, (n, first, have) = next((k, x) for k, x in enumerate(album(len(items))) if x[1] <= at < x[1] + x[2])
        big = star(n, page, items[first:first + have])['big']
        warm([big], 2)
        x, y, w, h = 590, 740, 192, 108
        full, rest = divmod(have, n)
        for i, (px, py, pw, ph) in ((6171, (0, full + (1 if rest else 0), n, n - full - (1 if rest else 0))), (6172, (0, full, n - rest if rest else 0, 1 if rest else 0))):
            c = self.getControl(i)
            c.setPosition(x + w * px // n, y + h * py // n)
            c.setWidth(max(1, w * pw // n))
            c.setHeight(max(1, h * ph // n) if pw and ph else 1)
        r, k = divmod(at - first, n)
        for i in (6173, 6174):
            c, o = self.getControl(i), 0 if i == 6173 else 3
            c.setPosition(x + w * (n - 1 - k) // n - o, y + h * r // n - o)
            c.setWidth(w // n + 2 * o)
            c.setHeight(h // n + 2 * o)
        short = n * n - have
        for key, v in dict(size=n, tile=items[at]['big'], mine='נוסף לפסיפס שלכם' if at == len(items) - 1 else 'כבר נמצא בפסיפס שלכם', left='הפסיפס מלא!' if not short else '%d מתוך %d. עוד אחד והוא מלא' % (have, n * n) if short == 1 else '%d מתוך %d. עוד %d והוא מלא' % (have, n * n, short), big=big).items():
            self.setProperty(key, str(v))
        return True

    def onAction(self, action):
        if not self.getProperty('asked') and action.getId() not in BACK:
            return
        L.Verdict.onAction(self, action)

    def onClick(self, control):
        if self.getProperty('asked'):
            L.Verdict.onClick(self, control)


# ------------------------------------------------------------------ a puzzle for the children
class Puzzle(Window):
    posters = {}
    ACROSS, DOWN, X, Y, W, H = 4, 3, 320, 150, 1280, 720

    def setup(self, items):
        self.items, self.used, self.order = items, set(), None

    def onInit(self):
        if self.order is None:
            self.fresh()

    def fresh(self):
        left = [d for d in self.items if d[1] not in self.used] or self.items
        name, art = random.SystemRandom().choice(left)
        self.used.add(art)
        self.order = list(range(12))
        self.at, self.held, self.moves, self.open_ = 0, None, 0, False
        self.put(won='', fell='', out='', stars=0, held='', title=name, hint='', bg=art)
        self.film(dict(title=name, bg=art, poster=self.posters.get(art)))
        self.lay()
        self.start(self.mix)

    def lay(self):
        w, h = self.W // self.ACROSS, self.H // self.DOWN
        for cell, piece in enumerate(self.order):
            dx, dy = cell % self.ACROSS - piece % self.ACROSS, cell // self.ACROSS - piece // self.ACROSS
            self.getControl(6400 + piece).setPosition(self.X + dx * w, self.Y + dy * h)
        x, y = self.at % self.ACROSS, self.at // self.ACROSS
        self.getControl(6451).setPosition(self.X + x * w - 12, self.Y + y * h - 12)
        if self.held is not None:
            x, y = self.held % self.ACROSS, self.held // self.ACROSS
            self.getControl(6452).setPosition(self.X + x * w - 12, self.Y + y * h - 12)

    def mix(self):
        warm([self.getProperty('bg')], 4)
        if not self.wait(1.7):
            return
        r = random.SystemRandom()
        for _ in range(9):
            a, b = r.sample(range(12), 2)
            self.order[a], self.order[b] = self.order[b], self.order[a]
            self.lay()
            if not self.wait(.13):
                return
        while sum(i == p for i, p in enumerate(self.order)) > 3:
            r.shuffle(self.order)
        self.lay()
        self.put(hint='בוחרים חתיכה, ואז בוחרים איפה לשים אותה')
        self.open_ = True
        self.setFocusId(6455)

    def onAction(self, action):
        k = action.getId()
        if k in BACK:
            return self.leave()
        if not self.open_:
            return
        x, y = self.at % self.ACROSS, self.at // self.ACROSS
        x += {1: -1, 2: 1}.get(k, 0)
        y += {3: -1, 4: 1}.get(k, 0)
        if 0 <= x < self.ACROSS and 0 <= y < self.DOWN and k in (1, 2, 3, 4):
            self.at = y * self.ACROSS + x
            self.lay()

    def onClick(self, control):
        if control == 6462:
            self.leave()
        elif control == 6461:
            self.fresh()
        elif 6470 <= control < 6482 and self.open_:       # a finger lies on the piece itself: there is no frame to move first
            self.at = control - 6470
            self.onClick(6455)
        elif control == 6455 and self.open_:
            if self.held is None:
                self.held = self.at
                self.put(held=self.order[self.at])
            else:
                a, b = self.held, self.at
                self.held = None
                self.put(held='')
                if a != b:
                    self.moves += 1
                    self.order[a], self.order[b] = self.order[b], self.order[a]
            self.lay()
            if self.order == list(range(12)):
                self.open_ = False
                self.put(won=1, hint='', stars=3 if self.moves <= 11 else 2 if self.moves <= 17 else 1)
                self.start(self.whole)

    def whole(self):
        """The picture is whole and stands there for a moment. Then the wall falls over, and whoever was in it comes out; when nobody can, it stays and only the name falls."""
        there = self.drawn(dict(title=self.getProperty('title'), bg=self.getProperty('bg')), 1.2)
        if not self.wait(1.3):
            return
        if there:
            self.put(fell=1)
            if not self.wait(.6):
                return
        self.put(out=1)
        self.focus(6461, 90)


def puzzle(_=None):
    """Open to the children's profile as well: it shows only pictures that already stand in the children's own rows."""
    items = []
    for n in (5051, 5052, 5053, 5054, 5055, 5056):
        for j in range(min(20, u.count(n))):
            a = 'Container(%d).ListItemAbsolute(%d).' % (n, j)
            art, name = get(a + 'Art(fanart)'), u.clean(get(a + 'Title') or get(a + 'Label'))
            if art.startswith('http') and name and (name, art) not in items:
                items.append((name, art))
                Puzzle.posters[art] = get(a + 'Art(poster)')
    if not items:
        return u.note('התמונות עוד נטענות, נסו שוב בעוד רגע')
    show(Puzzle, 'InfPuzzle', items)


# ------------------------------------------------------------------ nobody has touched the remote for a while
TABS = ('movies', 'tv', 'continue', 'israeli', 'live', 'kids')
ROWS = {5011: 'movies', 5021: 'tv', 5051: 'kids'}


class Rest(Window):
    """The films of the home screen, one after the other, each with the time behind whoever it is about. OK opens its page, any other key goes back."""
    def setup(self, films):
        self.films, self.at = films, None

    def onInit(self):
        self.start(self.run)

    def run(self):
        k = 0
        while not self.gone:
            d, after = self.films[k % len(self.films)], self.films[(k + 1) % len(self.films)]
            warm([d['bg'], d['logo']], 3)
            self.at = d
            self.film(d, [after])
            self.put(clk=d['clk'], bg=d['bg'], logo=d['logo'], title=d['title'], meta=d['meta'], place=d['place'], hint='לחצו אישור לפרטים')
            soon([d['bg'], after['bg']])
            if not self.wait(.45):
                return
            self.put(show=1)
            for _ in range(28 if len(self.films) > 1 else 7200):
                if not self.wait(.5):
                    return
                if not vis('Window.IsActive(home) + !Player.HasMedia'):
                    return self.leave()
            self.put(show='')
            if not self.wait(.8):
                return
            k += 1

    def place(self, clk):
        """The time where it can be read: 'R1430' on the right in size 1 round x 1430; 'M185' with the hours and the minutes 185 from the middle."""
        if not clk:
            return self.put(mid='', size='')
        mid, size = clk[0] == 'M', clk[1] if clk[0] != 'M' else '0'
        x = int(clk[1:] if mid else clk[2:])
        half = 112 * (1, .9, .8, .7)[int(size)]
        self.put(mid=mid, size=size)
        if mid:
            self.getControl(6197).setPosition(960 - x - 420, 118)
            self.getControl(6198).setPosition(960 + x, 118)
        else:
            self.getControl(6195).setPosition(x - 420, 118)
        self.getControl(6196).setPosition((960 - x - 178 if mid else x) - 370, int(288 + half + 22))

    def onAction(self, action):
        i = action.getId()
        if i in (0, 88, 89, 91):        # the volume does not wake it
            return
        self.leave(self.at if i in (7, 11, 100) else None)


def resting(only=''):
    """What the home screen shows right now, with somebody the time can stand behind."""
    child = vis('Skin.HasSetting(POVILChild) | String.IsEqual(Window(home).Property(POVIL.ChildProfile),true)')
    out = []
    where = {}
    for folder in (deep62.FILMS, deep62.ROOT):
        try:
            with open(os.path.join(folder, 'clock.json'), encoding='utf8') as f:
                where.update(json.load(f))
        except (OSError, ValueError, TypeError):
            pass
    behind = lambda s: where.get(s, '') if deep62.SHELF or deep62.where(s) else ''          # somebody has to be there for the time to stand behind
    for n in (5051,) if child else (5011, 5021):
        for j in range(min(20, u.count(n))):
            a = 'Container(%d).ListItemAbsolute(%d).' % (n, j)
            bg, title = get(a + 'Art(fanart)'), u.clean(get(a + 'Title') or get(a + 'Label'))
            if not bg.startswith('http') or not title:
                continue
            logo, rank = get(a + 'Art(povil_logo)') or get(a + 'Art(clearlogo)'), get(a + 'Property(povil_rank)')
            out.append(dict(row=n, at=j, bg=bg, clk=behind(deep62.stem(bg)), title=title, logo=logo if logo.startswith('http') else '', meta='   ·   '.join(x for x in (get(a + 'Year'), get(a + 'Genre')) if x), place='מקום %s בבילד השבוע' % rank if rank else ''))
    good = [d for d in out if d['clk'].startswith(only or tuple('RLM'))]
    out = good if len(good) > 2 or only and good else out
    random.Random(home.getProperty('inf.seed') or None).shuffle(out)
    return out


def reach(d):
    """The page of that film, opened from its own place in the row."""
    def until(what, seconds=3):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not vis(what):
            xbmc.sleep(30)
        return vis(what)
    tab = ROWS[d['row']]
    if u.p('povil.tab') != tab:
        i = next((9600 + 16 * p + TABS.index(tab) for p in range(11) if vis('Control.IsVisible(%d)' % (9600 + 16 * p + TABS.index(tab)))), None)
        if i is None:
            return
        xbmc.executebuiltin('SetFocus(%d)' % i)
        until('String.IsEqual(Window(home).Property(povil.tab),%s)' % tab)
        xbmc.sleep(200)
    for _ in range(12):
        xbmc.executebuiltin('SetFocus(%d,%d,absolute)' % (d['row'], d['at']))
        if until('Control.HasFocus(%d)' % d['row'], .25):
            xbmc.sleep(260)
            return xbmc.executebuiltin('Action(Info)')


def rest(only=''):
    if u.p('inf.rest'):
        return
    films = resting(only)
    if not films:
        return
    home.setProperty('inf.rest', '1')
    try:
        d = show(Rest, 'InfRest', films)
    finally:
        home.clearProperty('inf.rest')
    if d:
        reach(d)


ACTIONS = dict(dive=dive, duel=duel, guess=guess, mosaic=mosaic, puzzle=puzzle, rest=rest)
if __name__ == '__main__':
    if home.getProperty('inf.seed'):        # a test wants the same films every time
        random.seed(home.getProperty('inf.seed'))
    try:
        ACTIONS[sys.argv[1]](*sys.argv[2:3])
    except Exception as exc:
        import traceback
        xbmc.log('[Onyx endless] %s in %s: %s' % (type(exc).__name__, str(sys.argv[1:2])[:20], traceback.format_exc().strip().splitlines()[-2].strip()[:120]), xbmc.LOGWARNING)
        u.note('משהו לא הסתדר, נסו שוב עוד רגע')
    finally:
        wait62.over()
