# -*- coding: utf-8 -*-
"""When can it be seen well at home?  A new film: is there a good copy by now, or is it still only in the cinemas, and until when.  A series: when is the next episode.
One question to TMDb about whatever the eye rests on (through POV's own client, like the rest of the skin), kept for half a day. Nothing is asked about old films, nothing for a child."""
import datetime, json, os, threading, time

MONTHS = 'ינואר פברואר מרץ אפריל מאי יוני יולי אוגוסט ספטמבר אוקטובר נובמבר דצמבר'.split()
WEEK = 'שני', 'שלישי', 'רביעי', 'חמישי', 'שישי', 'שבת', 'ראשון'
KEEP, MOST = 43200, 400
STREAMING = {213, 1024, 2739, 2552, 453, 3186, 4330, 3353, 1436, 4353}          # TMDb's numbers of the services that put an episode out on the morning of its day (the Wizard's pov_air_time.py has the same list for POV)


def day(s):
    try:
        return datetime.date(*(int(x) for x in str(s)[:10].split('-')))
    except (TypeError, ValueError):
        return None


def film(raw):
    """The first day in a cinema and the first day at home (bought, rented, streamed, on television or on a disc), anywhere in the world."""
    d = {'c': [], 'h': []}
    for land in raw.get('results') or []:
        for r in land.get('release_dates') or []:
            k, s = {2: 'c', 3: 'c', 4: 'h', 5: 'h', 6: 'h'}.get(r.get('type')), str(r.get('release_date') or '')[:10]
            if k and day(s):
                d[k].append(s)
    return {k: min(v) for k, v in d.items() if v}


def here(s, streams, offset=0):
    """The day of an episode as POV counts it, so that no two days stand on one screen: TMDb tells the evening it is on in America, which is the next day here; a streaming service puts it out on the day itself."""
    d = day(s)
    return str((datetime.datetime(d.year, d.month, d.day, 20) + datetime.timedelta(hours=5 + offset - 17 * bool(streams))).date()) if d else ''


HOURS = []


def offset():
    """The hours somebody told POV to add. Asked once: POV's settings are a long file, and a row of series has hundreds of days."""
    if not HOURS:
        try:
            import xbmcaddon
            HOURS.append(int(float(xbmcaddon.Addon('plugin.video.pov').getSetting('datetime.offset') or 0)))
        except Exception:
            HOURS.append(0)
    return HOURS[0]


def held(info, s):
    """The same for a day out of what POV keeps about a series (the Wizard has POV keep the numbers of its networks)."""
    on_ = (info.get('extra_info') or {}).get('povil_networks') or []
    return day(here(s, bool(on_) and all(x in STREAMING for x in on_), offset()))


def series(raw, offset=0):
    n, l, on_ = raw.get('next_episode_to_air') or {}, raw.get('last_episode_to_air') or {}, [x.get('id') for x in raw.get('networks') or [] if isinstance(x, dict)]
    streams = bool(on_) and all(x in STREAMING for x in on_)
    return {'n': here(n.get('air_date'), streams, offset), 'e': n.get('episode_number') or 0, 'q': n.get('season_number') or 0,
            'l': here(l.get('air_date'), streams, offset), 'f': l.get('episode_number') or 0, 'g': l.get('season_number') or 0, 's': str(raw.get('status') or ''), 'm': raw.get('number_of_seasons') or 0}


def on(d, today):
    """How one says when: today, tomorrow, on Thursday, in 19 days, on 14 January."""
    n = (d - today).days
    if n in (0, 1, 2):
        return ('היום', 'מחר', 'מחרתיים')[n]
    if n < 7:
        return 'ביום ' + WEEK[d.weekday()] if d.weekday() != 5 else 'בשבת'
    if n <= 45:
        return 'בעוד %d ימים' % n
    return 'ב־%d ב%s' % (d.day, MONTHS[d.month - 1]) + (' %d' % d.year if d.year != today.year else '')


def since(d, today):
    n = (today - d).days
    return ('מהיום', 'מאתמול', 'מלפני יומיים')[n] if n < 3 else 'מ־%d ב%s' % (d.day, MONTHS[d.month - 1]) + (' %d' % d.year if d.year != today.year else '')


def told(kind, d, today):
    """(which thing of gold, what it is, when, 1 = only on the page of the film), or None: nothing worth a line."""
    if kind == 'movie':
        c, h = day(d.get('c')), day(d.get('h'))
        if h and h <= today:
            n = (today - h).days
            return ('home', 'כבר בבית', 'עותק טוב ' + since(h, today), n > 30) if n <= 150 else None
        if h:
            return ('reel', 'עדיין בקולנוע', 'עותק טוב ' + on(h, today), False) if c and c <= today else ('week', 'עוד לא יצא', 'לצפייה בבית ' + on(h, today), False)
        if c and c <= today:
            return ('reel', 'עדיין בקולנוע', 'אין עדיין תאריך לעותק טוב', False) if (today - c).days <= 180 else None
        return ('week', 'עוד לא יצא', 'בקולנוע ' + on(c, today), False) if c else None
    n, l, e, q = day(d.get('n')), day(d.get('l')), d.get('e'), d.get('q')
    if l and l > today:             # (it has been on in America: here it is tomorrow's)
        n, l, e, q = l, None, d.get('f'), d.get('g')
    if n and n < today:             # (what was asked yesterday: that one is out meanwhile)
        n, l = None, max(l or n, n)
    if l and 0 <= (today - l).days < 3 and not (n and n <= today):
        return 'live', 'יש פרק חדש', since(l, today), False
    if n and n >= today:
        far = (n - today).days > 30
        return ('week', 'עונה %d מתחילה' % q, on(n, today), far) if e == 1 and q else ('week', 'פרק חדש', on(n, today), far)
    m = d.get('m') or 0
    seasons = 'עונה אחת' if m == 1 else 'שתי עונות' if m == 2 else '%d עונות' % m
    if d.get('s') == 'Ended' and m:
        return 'check', 'הסדרה הסתיימה', seasons, True
    if d.get('s') == 'Canceled' and m:
        return 'check', 'הסדרה בוטלה', 'אחרי ' + seasons, True
    if d.get('s') == 'Returning Series':
        return 'week', 'העונה הבאה', 'אין עדיין תאריך', True


class Out:
    """want(key, name) from the loop; the answer lies in .now = (key, told) as soon as there is one."""
    def __init__(self, log):
        self.log, self.turn, self.wish, self.now, self.end, self.kept, self.read, self.path, self.bad = log, threading.Condition(), None, (None, None), False, None, None, '', 0
        self.runs, self.day, self.done = False, '', None

    def want(self, key):
        day = time.strftime('%j')          # (midnight goes by while somebody stands there: 'tomorrow' is today)
        with self.turn:
            if key == self.wish and day == self.day:
                return
            self.wish, self.day, self.done, self.now = key, day, None, (None, None)
            if not self.runs:
                self.runs = True
                threading.Thread(target=self.run, name='OnyxFiveOut', daemon=True).start()
            self.turn.notify_all()

    def stop(self):
        with self.turn:
            self.end = True
            self.turn.notify_all()

    def open(self):
        import onyx21 as u
        self.path = os.path.join(str(u.store), 'when5.json')
        try:
            with open(self.path, encoding='utf8') as f:
                self.kept = json.load(f)
        except (OSError, ValueError):
            self.kept = {}
        if not isinstance(self.kept, dict):
            self.kept = {}
        import catalog22
        self.read = catalog22.provider(u)
        self.offset = offset()

    def ask(self, key):
        kind, num = ('movie', key[5:]) if key.startswith('movie') else ('tvshow', key[6:])
        k = self.kept.get(key)
        if not (isinstance(k, list) and len(k) == 2 and 0 <= time.time() - k[0] < KEEP):
            raw = self.read('/3/movie/%s/release_dates' % num if kind == 'movie' else '/3/tv/%s?language=he-IL' % num)
            if not isinstance(raw, dict):          # (nobody answered: what was known yesterday is better than nothing)
                self.bad = time.time()
                if not isinstance(k, list):
                    return None
            else:
                k = [int(time.time()), film(raw) if kind == 'movie' else series(raw, self.offset)]
                self.kept.pop(key, None)
                self.kept[key] = k
                for old in list(self.kept)[:-MOST]:
                    self.kept.pop(old)
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                with open(self.path + '.new', 'w', encoding='utf8') as f:
                    json.dump(self.kept, f)
                os.replace(self.path + '.new', self.path)
        return told(kind, k[1], datetime.date.today())

    def run(self):
        while not self.end:
            with self.turn:
                if self.wish == self.done or time.time() - self.bad < 60:          # (no network: not again for a minute)
                    self.turn.wait(20)
                    continue
                key = self.wish
            try:
                if self.read is None:
                    self.open()
                self.now = key, self.ask(key) if key else None
            except InterruptedError:          # (a child's profile)
                self.now = key, None
            except Exception as e:
                self.log('when: %s' % type(e).__name__)
                self.now, self.bad = (key, None), time.time()
            self.done = key
