# -*- coding: utf-8 -*-
"""What a channel is showing, and its picture for the screen of the golden television (or for the window of the radio).
    told(name, about)      out of the two texts the add-on writes: the channel, the programme that is on, from when to when, its story, and what comes after it
    far(start, end)        how much of it is over, and how many minutes are left
    guided(channel)        what Kodi's own guide knows of one of the viewer's channels
    Air(put, tuned, cut)   hear(line, name, now) and step(now): everything the screen says of the channel it is on; and in the lists of programmes: whose seasons and episodes these are
    Tuned(folder)          tune(kind, picture) lays a channel's own picture into the glass, in a thread; ready(kind, picture) says where it is, '' when it cannot be had"""
import calendar, io, json, os, re, threading, time, zlib
from urllib.parse import unquote_plus
TAG = re.compile(r'\[/?(?:COLOR|B|I|LIGHT|UPPERCASE|LOWERCASE|CAPITALIZE)\b[^\]]*\]')
HOURS = re.compile(r'\[\s*(\d{1,2}:\d\d)\s*[-\u2013]\s*(\d{1,2}:\d\d)\s*\]')
PART = re.compile(r'\[COLOR [^\]]*\](.*?)\[/COLOR\]', re.S)
KEEP, OLD = 90, 30 * 86400        # pictures that stay in the folder (some 100 KB each), and for how long
SEP = '\u00b6'                     # between the parts of a line the screen writes for us
SEASON = re.compile(r'(?:\u05e2\u05d5\u05e0\u05d4|\u05e2\u05d5\u05e0\u05ea)\s|\d{4}$')        # a season, or a year
LIVE, RADIO, LATER = '\u05e9\u05d9\u05d3\u05d5\u05e8 \u05d7\u05d9', '\u05e8\u05d3\u05d9\u05d5', '\u05d0\u05d7\u05e8 \u05db\u05da: %s  \u00b7  %s'


def plain(t):
    return re.sub(r'\s+', ' ', TAG.sub('', t.replace('[CR]', ' '))).strip()


def told(name, about=''):
    """-> the channel, the programme, (from, to) or None, its story, and what comes after it: [(from, to, programme), ...]"""
    on = HOURS.search(name)
    parts = [x for x in (plain(HOURS.sub('', p)) for p in PART.findall(name)) if x]
    if on and len(parts) > 1:               # each part has a colour of its own: the channel, the programme, the hours
        channel, now = parts[0], ' '.join(parts[1:])
    else:
        channel, now = plain(HOURS.sub('', name)), ''
    story, after = [], []
    for line in re.split(r'\[CR\]|\n', about):
        h = HOURS.search(line)
        line = plain(HOURS.sub('', line))
        if h and line:
            if on and (h[1], h[2]) == (on[1], on[2]):           # the one that is on, once more
                now = now or line
            else:
                after.append((h[1], h[2], line))
        elif line and not after and line not in (now, channel):
            story.append(line)
    return channel, now, (on[1], on[2]) if on else None, ' '.join(story), after


def here(t):
    """'2026-12-24 17:50:00', which is how Kodi writes the time of Greenwich -> '19:50', the clock of this room"""
    n = [int(x) for x in re.findall(r'\d+', t)]
    return '%02d:%02d' % time.localtime(calendar.timegm(tuple(n[:6])))[3:5] if len(n) > 5 else ''


def guided(channel):
    """A channel with its broadcastnow and broadcastnext (PVR.GetChannelDetails) -> [(from, to), programme, story] of what is on, without a name when nobody
    knows, and of what comes after it; [] when there is no guide for it"""
    found = []
    for k in ('broadcastnow', 'broadcastnext'):
        x = channel.get(k) or {}
        hours = here(x.get('starttime') or ''), here(x.get('endtime') or '')
        known = x.get('title') and all(hours)
        found.append((hours, plain(x['title']), plain(x.get('plot') or x.get('plotoutline') or '')) if known else (None, '', ''))
    return found if any(x[1] for x in found) else []


def tidy(name):
    """'[COLOR orange]01.01.26[/COLOR] - [COLOR yellow]the name[/COLOR]' -> the name, the date"""
    t = re.sub(r'^\*?\s*-{3,}\s*|\s*-{3,}$', '', plain(name))
    m = re.match(r'(\d{1,2}[./]\d{1,2}[./]\d{2,4})\s*[-\u2013]\s*(.+)', t)
    return (m[2], m[1]) if m else (t, '')


def programme(path):
    """The name an add-on's list was opened by: '...?name=%5BCOLOR+orange%5D...' -> the name"""
    m = re.search(r'[?&]name=([^&]*)', path)
    return plain(unquote_plus(unquote_plus(m[1]))) if m else ''


def far(start, end, at=None):
    """('19:50', '21:30') -> how much of it is over (0 to 100) and the minutes that are left, or None when it is not on now"""
    at = at or time.localtime()[3:5]
    a, b, now = [int(h) * 60 + int(m) for h, m in (start.split(':'), end.split(':'), at)]
    if b <= a:                      # over midnight
        b += 1440
        if now < a - 720:
            now += 1440
    if not a <= now < b:
        return None
    return round(100. * (now - a) / (b - a)), b - now


def left(minutes):
    if minutes == 1:
        return '\u05e2\u05d5\u05d3 \u05d3\u05e7\u05d4 \u05dc\u05e1\u05d5\u05e3'                 # another minute to the end
    if minutes < 100:
        return '\u05e2\u05d5\u05d3 %d \u05d3\u05e7\u05d5\u05ea \u05dc\u05e1\u05d5\u05e3' % minutes
    return ''


def edge(im):
    """-> the colour a picture has along its border (None: nothing is there), and whether it is one colour all the way round"""
    small = im.resize((24, 24))
    ring = [small.getpixel(p) for k in range(24) for p in ((k, 0), (k, 23), (0, k), (23, k))]
    full = sorted(p[:3] for p in ring if p[3] > 200)
    if len(full) <= len(ring) * .7:
        return None, True
    c = full[len(full) // 2]
    return c, sum(max(abs(a - b) for a, b in zip(p, c)) < 22 for p in full) > len(full) * .9


def laid(im, glass, about):
    """A picture of any shape, as the glass shows it: whole, on the colour of its own border."""
    from PIL import Image, ImageChops, ImageStat
    w, h = about['flat']
    im = im.convert('RGBA')
    back, even = edge(im)
    if back is None:                # no border: a dark screen for light letters, a light one for dark letters
        there = im.split()[3].point(lambda v: 255 if v > 60 else 0)
        back = (14, 16, 22) if ImageStat.Stat(im.convert('L'), there).mean[0] > 90 else (226, 228, 232)
    elif even:                      # a sign on one colour: what is written, without the empty part round it
        there = ImageChops.difference(im.convert('RGB'), Image.new('RGB', im.size, back)).convert('L').point(lambda v: 255 if v > 24 else 0)
    box = there.getbbox() if even else None
    if box:
        im = im.crop(box)
    k = min(w * .80 / im.width, h * .72 / im.height) if box else min(w / im.width, h / im.height)
    if not even and .8 < im.width * h / (im.height * w) < 1.3:      # a photograph of about this shape fills it
        k = max(w / im.width, h / im.height)
    size = max(1, round(im.width * k)), max(1, round(im.height * k))
    flat = Image.new('RGB', (w, h), back)
    im = im.resize(size, Image.LANCZOS)
    x, y = (w - size[0]) // 2, (h - size[1]) // 2
    if not even:                    # what is beside a picture that does not fill the glass: its own border, drawn on
        for a, b, x0, y0 in (((0, 0, 2, size[1]), (x + 1, size[1]), 0, y), ((size[0] - 2, 0, size[0], size[1]), (x + 1, size[1]), x + size[0], y)) if x > 0 else (((0, 0, size[0], 2), (size[0], y + 1), x, 0), ((0, size[1] - 2, size[0], size[1]), (size[0], y + 1), x, y + size[1])) if y > 0 else ():
            flat.paste(im.crop(a).convert('RGB').resize(b), (x0, y0))
    flat.paste(im, (x, y), im)
    seen, shine, _, a = glass.split()
    out = flat.transform(glass.size, Image.PERSPECTIVE, about['lay'], Image.BICUBIC)
    out = ImageChops.screen(ImageChops.multiply(out, Image.merge('RGB', (seen,) * 3)), Image.merge('RGB', (shine,) * 3))
    out.putalpha(a)
    return out


class Tuned:
    def __init__(self, folder, glasses, picture, log=lambda t: None):
        self.folder, self.glasses, self.picture, self.log = folder, glasses, picture, log
        self.todo, self.bad, self.have, self.end = [], {}, {}, False
        self.lock, self.busy = threading.Lock(), False

    def file(self, kind, p):
        return os.path.join(self.folder, 'tv_%s_%08x.png' % (kind, zlib.crc32(p.encode('utf8')) & 0xffffffff))

    def ready(self, kind, p):
        """Where the picture is; '' when there is none to be had; None while nobody knows."""
        if self.bad.get(p, 0) > time.time():
            return ''
        return self.have.get((kind, p))

    def tune(self, kind, p, now=True):
        """now: the screen is on this one, so it comes before the ones beside it."""
        with self.lock:
            if (kind, p) in self.have or self.bad.get(p, 0) > time.time() or kind not in ('live', 'radio') or not p:
                return
            if (kind, p) in self.todo:
                self.todo.remove((kind, p))
            if now:
                self.todo.append((kind, p))
            else:
                self.todo.insert(0, (kind, p))
            del self.todo[:-6]
            if self.busy:
                return
            self.busy = True
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while not self.end:
            with self.lock:
                x = self.todo.pop() if self.todo else None
                if x is None:
                    self.busy = False
                    return
            try:
                self.have[x] = self.one(*x)
            except Exception as e:              # no Pillow, no network, not a picture: the television shows its own sign
                self.bad[x[1]] = time.time() + 300
                self.log('channel %s' % type(e).__name__)
        self.busy = False

    def one(self, kind, p):
        to = self.file(kind, p)
        try:
            if time.time() - os.path.getmtime(to) < OLD:
                return to
        except OSError:
            pass
        from PIL import Image
        with open(os.path.join(self.glasses, 'glass.json'), encoding='utf8') as f:
            about = json.load(f)[kind]
        im = Image.open(io.BytesIO(self.picture(p)))
        if im.width * im.height > 9000000:
            raise ValueError('too large')
        if im.format == 'JPEG':
            im.draft('RGB', (1024, 1024))
        out, b = laid(im, Image.open(os.path.join(self.glasses, 'g_%s.png' % kind)), about), io.BytesIO()
        out.save(b, 'PNG', compress_level=1)
        os.makedirs(self.folder, exist_ok=True)
        self.fewer()
        with open(to + '.new', 'wb') as f:
            f.write(b.getvalue())
        os.replace(to + '.new', to)
        return to

    def fewer(self):
        """The oldest ones go."""
        all_ = []
        for n in os.listdir(self.folder):
            if n.startswith('tv_'):
                try:
                    all_.append((os.path.getmtime(os.path.join(self.folder, n)), n))
                except OSError:
                    pass
        for _, n in sorted(all_)[:-KEEP]:
            try:
                os.remove(os.path.join(self.folder, n))
            except OSError:
                pass
        self.have = {k: v for k, v in self.have.items() if os.path.exists(v)}

    def stop(self):
        self.end = True


class Air:
    """put(name, text) writes a property of the home window:
        d.a.ch, d.a.on                  the channel, and the programme that is on (without one: that it is live, and the channel)
        d.a.fr, d.a.to, d.a.pc, d.a.le  its hours, how much of it is over, and how long it still goes on
        d.a.st, d.a.nx                  its story, and what comes after it
        d.a.tv, d.a.sn                  the picture for the glass; snow as long as there is none
        d.a.pr, d.a.wh                  in a list of programmes: whose list this is, and what belongs under a name (whose season, from which day)
        d.nf, d.nm                      a name with an add-on's colours in it, and the same without them"""
    CHANNEL, LIST = 'ch on fr to pc le st nx tv sn'.split(), ('pr', 'wh')

    def __init__(self, put, tuned, cut, calm=False, guide=lambda number: []):
        self.put, self.tuned, self.cut, self.calm, self.guide = put, tuned, cut, calm, guide
        self.line = self.raw = self.about = None
        self.name = self.whose = ''
        self.waits = self.near = False
        self.since = self.next = 0
        self.tell(self.CHANNEL + list(self.LIST), {})

    def tell(self, keys, what):
        for k in keys:
            self.put('d.a.' + k, what.get(k, ''))

    @property
    def high(self):
        """How much room there is for the name of a programme; 0: as much as for a film's."""
        return self.about['high'] if self.about else 0

    def hear(self, line, raw, now):
        """line: what the screen says of the channel, or of the list; raw: the name that is written now. -> the name to write"""
        if line != 'same' and (line, raw) != (self.line, self.raw):         # ('same': the list is still on its way, so everything stays)
            was, self.line, self.raw = self.line, line, raw
            kind, _, rest = line.partition(SEP)
            kind, _, high = kind.partition(':')
            self.name = tidy(raw)[0] if '/COLOR]' in raw or '/B]' in raw else ''
            if kind in ('live', 'radio', 'pvr', 'folder', 'sign', 'dial'):
                if line != was:
                    self.channel(kind, int(high or 0), rest, now)
            else:
                if self.about:
                    self.about, self.waits = None, False
                    self.tell(self.CHANNEL, {})
                if kind == 'list':
                    self.list(rest, raw)
                elif (was or '')[:4] == 'list':
                    self.tell(self.LIST, {})
            if self.name and not (self.about and self.about['on']):
                self.put('d.nm', self.name)
                self.put('d.nf', raw)
        return self.about and self.about['on'] or self.name or raw

    def list(self, path, raw):
        whose, (name, day) = programme(path), tidy(raw)
        if SEASON.match(name):                  # the seasons of a programme: each of them is called by the programme's name
            self.whose, self.name, under = whose, whose or name, name if whose else ''
        elif SEASON.match(whose):               # inside a season nobody says any more whose it is
            whose, under = self.whose, '  \u00b7  '.join(x for x in (self.whose, whose, day) if x)
        else:
            under = '  \u00b7  '.join(x for x in (whose if whose != name else '', day) if x)
        self.tell(self.LIST, {'pr': whose, 'wh': under})

    def channel(self, kind, high, rest, now):
        own = re.search(r'[?&]id=(\d+)', rest) if kind == 'pvr' else None         # one of the viewer's own
        own = own and int(own[1])
        if kind == 'pvr':
            logo, channel, on = (rest.split(SEP) + [''] * 3)[:3]
            channel, on, hours, story, after = plain(channel), plain(on), None, '', []
        else:
            logo, name, story = (rest.split(SEP, 2) + [''] * 3)[:3]
            channel, on, hours, story, after = told(name, story)
        folder, kind = kind in ('folder', 'sign', 'dial'), 'radio' if kind in ('radio', 'dial') else 'live'         # (a folder with a channel's sign: what is in it is not on now; and a window that knows itself what is on)
        same = self.about and (self.about['kind'], self.about['logo'], self.about['channel']) == (kind, logo, channel)
        self.about = {'kind': kind, 'high': high, 'logo': logo, 'channel': channel, 'on': '' if folder else on or channel, 'all': [] if folder else [(hours, on, story)] + [((x[0], x[1]), x[2], '') for x in after], 'own': own}
        self.tell(self.LIST, {})
        if not same:                            # another channel: snow, and then its picture
            self.since, self.waits, self.near = now, True, True
            self.tuned.tune(kind, logo)
            if not self.calm:
                self.put('d.a.sn', '1')
                self.put('d.a.tv', '')
        self.say(now)

    def say(self, now):
        """What is on may have ended since the list was read; then the one after it is on."""
        self.next, x = now + 15, self.about
        if not x['all']:
            return self.tell(self.CHANNEL[:8], {})
        if x['own']:
            x['all'] = self.guide(x['own']) or x['all']
        at = next((k for k, (h, _, _) in enumerate(x['all']) if h and far(*h)), None)
        hours, on, story = x['all'][at or 0]
        over = far(*hours) if at is not None else None
        after = next(((h, n) for h, n, _ in x['all'][(at or 0) + 1:] if h and n), None) if at is not None or x['own'] else None
        x['on'] = on or x['channel']
        self.tell(self.CHANNEL[:8], {
            'ch': x['channel'] if on else RADIO if x['kind'] == 'radio' else LIVE, 'on': x['on'], 'st': story, 'nx': self.cut(LATER % (after[0][0], after[1]), 740, 26) if after else '',
            'fr': hours[0] if over else '', 'to': hours[1] if over else '', 'pc': str(max(1, over[0])) if over else '', 'le': left(over[1]) if over else ''})

    def step(self, now):
        """Once in every turn of the loop. -> what kind of picture the channels beside this one need, when it is time to get them"""
        if not self.about:
            return None
        if self.waits:
            file = self.tuned.ready(self.about['kind'], self.about['logo']) if self.about['logo'] else ''
            if file is None and now - self.since > 9:
                file = ''
            if file is not None and (self.calm or now - self.since > .2):
                self.waits = False
                self.put('d.a.tv', file)
                self.put('d.a.sn', '')
        if now > self.next:                     # the minutes go by
            self.say(now)
        if self.near and now - self.since > .3:
            self.near = False
            return self.about['kind']
        return None
