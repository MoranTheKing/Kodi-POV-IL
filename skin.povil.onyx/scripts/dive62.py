# -*- coding: utf-8 -*-
"""A picture inside a picture: what the camera flies through on its way to a film.
Every film on the way is drawn once, the way it looks on the stage: its picture as the window shows it, and whoever steps out of it. Two small files a film, so nothing is left to work out while the camera flies."""
import io, json, os, random, re, sys, threading, time
import xbmc, xbmcgui, xbmcvfs
import deep62
from later62 import picture
home = xbmcgui.Window(10000)
WINDOW, AROUND = (96, 200, 1728, 646), (0, -60, 1920, 1200)      # the window in the onyx, and as far as somebody reaches out of it (halves of these are drawn)
FOLDER = 'special://temp/onyx/'
LONG, SHORT = (6, 3.74), (5, 2.98)      # how many films a flight passes, the last one included, and how long it takes (fly62.py)
TURN = 1.94                         # by then the last window of the short flight has to be there: it is about to be seen
SLOW, SMALL = .7, .45               # a device that needs longer than this for one film is not made to fly; one with little memory has to be quicker still
POOR = 18                           # fewer pictures a second than this are no flight
PAUSE = 1.5                         # so long the short flight waits for what it is going to land on, before it sets off without knowing
CUT = .5                            # whoever is cut off straight over more of the picture's height than this does not step out on the way
GOLDEN = ['special://skin/media/' + x for x in ('povil/deep/o_compass.jpg', 'povil/deep/o_reel.jpg', 'povil/deep/o_movies.jpg', 'povil/deep/o_moon.jpg', 'povil/deep/o_crown.jpg', 'povil/deep/o_live.jpg')]


def cameras():
    if not hasattr(cameras, 'all'):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'cams.json'), encoding='utf8') as f:
            cameras.all = json.load(f)
    return cameras.all


def empty(im, a, most=1):
    """The picture as if nobody stood in it: what lies round them flows into their place. (Whoever steps out is seen to move away from it, so they cannot stay behind in it as well.)
    None when they are cut off too plainly on the way to the words: then they are left where they are."""
    from PIL import Image, ImageFilter
    size = w, h = 120, 68
    there = a.resize(size, Image.BILINEAR).point(lambda v: 255 if v > 90 else 0).filter(ImageFilter.MaxFilter(5))      # (what is only half there stays in the picture)
    box = there.getbbox()
    if not box:
        return None
    for x, on in ((box[0], -1), (box[2] - 1, 1)):       # an outline that ends in a straight line ends there only because the words begin: the rest of them goes as well
        edge = there.crop((x, 0, x + 1, h))
        n = edge.histogram()[255]
        if 3 < x < w - 4 and n > 5:
            if n > h * most:
                return None
            there.paste(edge.resize((14, h)), (x - 14 if on < 0 else x + 1, 0), edge.resize((14, h)))
    small = im.resize(size, Image.BILINEAR)
    out = Image.composite(small.resize((1, 1), Image.BOX).resize(size), small, there)
    for r in (26, 18, 12, 8, 5, 3, 2, 2):
        out = Image.composite(out.filter(ImageFilter.GaussianBlur(r)), small, there)
    return Image.composite(out.resize(im.size, Image.BICUBIC), im, there.filter(ImageFilter.GaussianBlur(1)).resize(im.size, Image.BILINEAR))


def wide():
    """How much wider than a television this screen is (a phone held sideways: 1.25).  The stage keeps a film's picture in proportion there, so what is drawn here has to do the same."""
    try:
        k = xbmcgui.getScreenWidth() * 9. / (xbmcgui.getScreenHeight() * 16.)
    except Exception:
        return 1.
    return k if .5 < k < 3 and abs(k - 1) > .02 else 1.


def drawn(raw, outline, shadow, cam, end='', most=1):
    """The window with the film in it, the same window when nobody stands in it any more, and the one who stands in front (None, None: nobody). cam: how large the picture is and where its corner lies; end: the side on which it ends before the window does."""
    from PIL import Image, ImageChops
    size, x, y = cam
    im = Image.open(io.BytesIO(raw))
    if im.width * im.height > 9000000:
        raise ValueError('too large')
    if im.format == 'JPEG':
        im.draft('RGB', (960, 540))
    im = im.convert('RGB')
    w, h = im.size
    if w * 9 > h * 16:
        w = h * 16 // 9
    im = im.crop(((im.width - w) // 2, 0, (im.width - w) // 2 + w, min(h, int(round(w * 9 / 16.)))))        # filled from its top, as on the stage
    full = int(round(960 * size)), int(round(540 * size))
    k = wide()

    def fitted(i, how):          # as Kodi fits a picture into the stage: it fills it, from its top and from its middle
        if k > 1:
            return i.resize((full[0], int(round(full[1] * k))), how).crop((0, 0) + full)
        if k < 1:
            n = int(round(full[0] / k))
            return i.resize((n, full[1]), how).crop(((n - full[0]) // 2, 0, (n - full[0]) // 2 + full[0], full[1]))
        return i.resize(full, how)
    im = fitted(im, Image.BICUBIC)
    at = lambda box: (int(round((x - box[0]) / 2.)), int(round((y - box[1]) / 2.)))
    dark = None
    if end:                 # it goes dark towards its edge
        n, dark = max(2, int(210 * size)), Image.new('L', (full[0], 1), 255)
        for i in range(n):
            dark.putpixel((full[0] - 1 - i if end == 'R' else i, 0), int(255 * (i / float(n)) ** .8))
        dark = dark.resize(full)

    def window(there):
        out = Image.new('RGB', (WINDOW[2] // 2, WINDOW[3] // 2), (5, 5, 8))
        out.paste(Image.composite(there, Image.new('RGB', full, (5, 5, 8)), dark) if dark else there, at(WINDOW))
        return out
    a = fitted(Image.open(outline).convert('LA').getchannel('A'), Image.BILINEAR) if outline else None
    room = empty(im, a, most) if outline else None
    if not room:
        return window(im), None, None
    out = Image.new('RGBA', (AROUND[2] // 2, AROUND[3] // 2), (0, 0, 0, 0))
    place, black = at(AROUND), Image.new('RGB', full, 0)
    if shadow:
        a = fitted(Image.open(shadow).convert('LA').getchannel('A'), Image.BILINEAR).point(lambda v: v * 200 // 255)
        s = black.copy()
        s.putalpha(a)
        out.paste(s, (place[0] - 4, place[1] + 7))
    body = Image.composite(im, black, a.point(lambda v: 255 if v else 0))       # (nothing under what is not seen: a smaller file)
    body.putalpha(a)
    layer = Image.new('RGBA', out.size, (0, 0, 0, 0))
    layer.paste(body, place)
    out = Image.alpha_composite(out, layer)
    soft = Image.new('L', (out.width, 1), 255)          # on the stage the screen ends where the picture does; here one looks past its edge
    for i in range(46):
        soft.putpixel((i, 0), i * 255 // 46)
        soft.putpixel((out.width - 1 - i, 0), i * 255 // 46)
    out.putalpha(ImageChops.multiply(out.getchannel('A'), soft.resize(out.size)))
    return window(im), window(room), out


def told(p, about):
    """side of the words, colour, somebody there, camera, end -- of a picture, from its line in the index."""
    r = about.get(deep62.stem(p or ''))
    return (r[0] if r[0] in 'RL' else 'R', 'FF' + r[3:9], r[2] == '1', int(r[9], 16), r[10:11].strip('-')) if r else ('R', deep62.GOLD, False, 0, '')


def tidy(name, others=False):
    """Takes the pictures of this flight away; others: of all the flights but this one."""
    here = xbmcvfs.translatePath(FOLDER)
    try:
        for f in os.listdir(here):
            if f.startswith('v_') and f.startswith(name) != others:
                os.remove(os.path.join(here, f))
    except OSError:
        pass


def stop(p, about, name, first=False, last=False):
    """One film of the way -> its window, the window nobody stands in any more, whoever stands in front of it (both '' when nobody does), its light, the side where there is room, and how long the drawing took."""
    side, col, there, cam, end = told(p, about)
    raw = picture(p)
    from PIL import Image, ImageChops, ImageFilter          # (loading them is not part of the drawing)
    Image.preinit()
    t = time.monotonic()
    s = deep62.stem(p)
    at = there and deep62.where(s)
    file = lambda a: os.path.join(at, s + a + '.png') if at and os.path.exists(os.path.join(at, s + a + '.png')) else None
    window, room, who = drawn(raw, not last and file(''), file('s'), cameras()[cam if cam < len(cameras()) else 0], end, 1 if first else CUT)         # (who stands before the first one is seen to stand there already)
    here = xbmcvfs.translatePath(FOLDER)
    os.makedirs(here, exist_ok=True)
    window.save(os.path.join(here, name + '.jpg'), 'JPEG', quality=88)
    if who:
        room.save(os.path.join(here, name + 'r.jpg'), 'JPEG', quality=86)
        who.save(os.path.join(here, name + '.png'), 'PNG', compress_level=1)
    return FOLDER + name + '.jpg', FOLDER + name + 'r.jpg' if who else '', FOLDER + name + '.png' if who else '', col, side, time.monotonic() - t


class Flight:
    """The films of one flight. The first is on the screen already; the others are drawn while it is looked at, each one hanging in the one before it."""
    def __init__(self, put, about, log=lambda t: None, n=LONG[0]):
        self.put, self.about, self.log, self.n = put, about, log, n
        self.name = 'v_%x_' % (int(time.time() * 10) & 0xfffffff)
        self.lock, self.over, self.took, self.have, self.seen, self.tries = threading.Lock(), False, [], set(), [], 0

    def draw(self, k, queue):
        """Film k of the way: the first of these that can be drawn."""
        while not self.over:
            with self.lock:
                p = queue.pop(0) if queue else None
                self.tries += 1
                name = '%s%d_%d_' % (self.name, k, self.tries)          # (files of its own: what comes too late never takes the place of what hangs there by then)
            if p is None:
                return False
            try:
                window, room, who, col, side, took = stop(p, self.about, name, k == 0, k == self.n - 1)
            except Exception as e:          # no network, or a picture that cannot be read: the next one
                self.log('flight %s %s' % (deep62.stem(p)[:6], type(e).__name__))
                continue
            with self.lock:
                late = self.over or k in self.have
                if not late:
                    self.have.add(k)
                    self.took.append(took)
                    self.seen.append(deep62.stem(p))
            if late:
                tidy(name)
                return False
            self.put(**{'c%d' % k: who, 'b%d' % k: room, 'l%d' % k: col, 'e%d' % k: side, 'v%d' % k: window})
            return True
        return False

    def first(self, p):
        """What is on the screen when it begins."""
        tidy(self.name, True)
        done = self.draw(0, [p] * bool(p) + GOLDEN[:1])
        if done:
            best, n = pace()
            home.setProperty('d.took', '%.2f %d' % (min(best or 99, self.took[0]), n + 1))
        return done

    def again(self, p):
        """Another film has come to the screen before anybody set off: only the first one changes."""
        with self.lock:
            self.have.discard(0)
            gone = ['%s0_%d_' % (self.name, k) for k in range(1, self.tries + 1)]
        done = self.draw(0, [p] + GOLDEN[:1])
        for name in gone * done:            # (nobody can have set off with the ones before)
            tidy(name)
        return done

    def rest(self, way, end=None, limit=2.4, gone=lambda: False):
        """All the others; True when the camera may set off. end: where it lands, when that is known already."""
        until, queue = time.monotonic() + limit, [p for p in dict.fromkeys(way) if deep62.stem(p) not in self.seen]
        between = range(1, self.n - 1)
        if 0 not in self.have or self.took[0] > patience():
            return False
        jobs = [(k, q) for k, q in [(self.n - 1, [end])] * bool(end) + [(k, queue) for k in between] if k not in self.have]
        wanted = len(self.have) + len(jobs)

        def work():
            while not self.over:
                with self.lock:
                    job = jobs.pop(0) if jobs else None
                if not job:
                    return
                self.draw(*job)
        for _ in jobs[:3]:
            threading.Thread(target=work, daemon=True).start()
        while len(self.have) < wanted and time.monotonic() < until and not gone() and not self.over:
            time.sleep(.02)
        if end and self.n - 1 not in self.have or gone() or self.over:      # without the film itself there is nowhere to fly to
            if time.monotonic() >= until:
                home.setProperty('d.late', str(late() + 1))
            self.over = True
            return False
        home.clearProperty('d.late')
        spare = GOLDEN[1:]
        for k in between:               # whatever did not come in time: a golden thing of the skin's own hangs there
            if k not in self.have and not gone():
                self.draw(k, spare)
        return len(self.have) >= wanted

    def settle(self):
        """How long the device needs to have them all on the screen."""
        return min(.9, max(.16, 2.2 * max(self.took)))

    def clear(self):
        self.over = True
        self.put(**{a + str(k): '' for k in range(self.n) for a in 'vbc'})
        tidy(self.name)


def around(kind, now, about, most=12):
    """Films the home is showing anyway, and first of all those somebody steps out of."""
    rows = range(5011, 5016) if kind == 'movie' else range(5021, 5026)
    ask = ['Container(%d).ListItemAbsolute(%d).' % (r, i) for r in rows for i in range(1, 8)]
    got = xbmc.getInfoLabel('\n'.join('$INFO[%sArt(tvshow.fanart)]|$INFO[%sArt(fanart)]' % (x, x) for x in ask)).split('\n')
    out = [a or b for a, b in (x.strip().partition('|')[::2] for x in got)]
    out = [p for p in dict.fromkeys(out) if p.startswith('http') and deep62.stem(p) != deep62.stem(now or '')]
    random.shuffle(out)
    return sorted(out, key=lambda p: not told(p, about)[2])[:most]


def pace():
    """The shortest time in which this device has drawn a film, and how often it has tried."""
    best, n = (home.getProperty('d.took').split() + ['0', '0'])[:2]
    return float(best), int(n)


def late():
    """How many times in a row somebody has waited here for a flight that was not ready in time."""
    return int(home.getProperty('d.late') or 0)


def number(text):
    """'2976MB', '2.9 GB', '59.94' -> a number (of megabytes, of pictures a second)."""
    m = re.match(r'\s*(\d+(?:[.,]\d+)?)\s*(gi?b)?', str(text), re.I)
    return float(m.group(1).replace(',', '.')) * (1024 if m.group(2) else 1) if m else 0


def small():
    """The home goes easy on this device: three gigabytes or less, two cores, or it has turned out not to keep up."""
    return bool(home.getProperty('studio.eco'))


def spare():
    """A flight is over in four seconds and takes thirty megabytes. This much a small device needs for it: a home that keeps up, more than two cores, and some memory that nobody uses."""
    try:
        cores = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        cores = os.cpu_count() or 0
    total, free = (number(xbmc.getInfoLabel('System.Memory(%s)' % x)) for x in ('total', 'free'))
    return not home.getProperty('studio.throttle') and cores > 2 and total >= 1700 and free >= 500


def patience():
    """How long this device may take for one film."""
    return SMALL if small() else SLOW


def version():
    return xbmc.getInfoLabel('System.AddonVersion(skin.povil.onyx)') or '0'


def tired():
    """The pictures did not keep up when something flew here: not again before Kodi is started anew, and after the second time not with this version."""
    was = xbmc.getInfoLabel('Skin.String(DeepTired)').split()
    return bool(home.getProperty('d.tired')) or len(was) == 2 and was[0] == version() and was[1] != '1'


def watched(seconds, over):
    """Do the pictures keep up while it flies? Kodi counts them once a second, and its first number still tells of the rest before."""
    def look():
        since, best = time.monotonic(), 0
        while time.monotonic() - since < seconds:
            time.sleep(.1)
            if over():
                return
            if time.monotonic() - since > 2.1:
                best = max(best, number(xbmc.getInfoLabel('System.FPS')))
        if 0 < best < POOR and not home.getProperty('inf.slow'):
            again = xbmc.getInfoLabel('Skin.String(DeepTired)').split()[:1] == [version()]
            home.setProperty('d.tired', '1')
            xbmc.executebuiltin('Skin.SetString(DeepTired,%s %d)' % (version(), 2 if again else 1))
    threading.Thread(target=look, name='OnyxPace', daemon=True).start()


def still(tries=1):
    """Nothing flies on this device: the viewer wants it calm, the pictures did not keep up the last time, it is too small, nobody is made to wait a third time for nothing, or it has turned out to need too long for a film."""
    best, n = pace()
    return xbmc.getCondVisibility('Skin.HasSetting(Onyx2LowMotion)') or tired() or small() and not spare() or late() > 1 or best > patience() and n >= tries


def load():
    """What draws the films."""
    from PIL import Image, ImageChops, ImageFilter
    Image.preinit()


def loaded():
    """Loading that takes a small device a second or two, and nobody is made to wait for it there: what flies is what the home has drawn already."""
    return not small() or 'PIL.Image' in sys.modules


class Ahead:
    """While the eye rests on a button that opens a flight, its films are drawn already: when the button is pressed the camera can set off."""
    def __init__(self, about, log=lambda t: None):
        self.about, self.log, self.flight, self.busy, self.what = about, log, None, False, None
        self.told, self.props, self.calm, self.kind = '', {}, 0, ''            # what the home says of the films that are ready, all that belongs to them, until when nothing is drawn, and whether they are films or series
        if not still(3):            # loading what draws them takes longer than drawing them
            load()

    def look(self, button, p):
        door = deep62.DOORS.get(button)
        if self.busy:
            if not door and self.flight:            # the eye has moved on: what is there stays, and no more is drawn
                self.flight.over = True
            return
        if self.told and home.getProperty('d.fly') != self.told:        # somebody has set off with them: their pictures stay where they are, and the device has enough to do
            if self.flight:
                self.flight.over = True
            self.told, self.what, self.flight, self.calm = '', None, None, time.monotonic() + 4
        if not door or (button, p) == self.what or time.monotonic() < self.calm or still(3):
            return
        self.what = button, p
        kind, n, f = door[0], SHORT[0] if door[1] else LONG[0], self.flight
        # one flight is enough until somebody sets off: when another film comes to the screen only its first one changes, the others hang there already
        kept = self.told and (self.kind, f.n) == (kind, n) and len(f.have) > 2
        old = f if kept and deep62.stem(p) not in f.seen else None
        self.busy, self.told, self.kind = True, 'soon', kind
        home.setProperty('d.fly', 'soon')
        threading.Thread(target=self.make, args=(kind, n, p, old), name='OnyxAhead', daemon=True).start()

    def make(self, kind, n, p, old=None):
        def offer(**k):
            """Each film as soon as it is there; whoever sets off takes what there is, and the drawing ends."""
            with f.lock:
                if self.flight is not f or home.getProperty('d.fly') != self.told:
                    f.over = True
                    return
                self.props.update(k)
                self.told = json.dumps(dict(kind=kind, n=n, at=p, took=f.took[0], seen=f.seen, props=self.props))
                home.setProperty('d.fly', self.told)
        try:
            f = self.flight = old or Flight(offer, self.about, self.log, n)
            f.put, f.over = offer, False
            if old:
                f.again(p)
            else:
                self.props = {}
                way = around(kind, p, self.about)
                if len(way) > 2 and f.first(p):
                    f.rest(way, limit=8)
        except Exception as e:
            self.log('ahead: ' + type(e).__name__)
        if home.getProperty('d.fly') == 'soon':         # nothing has come of it
            home.clearProperty('d.fly')
            self.told = ''
        self.busy = False

    def stop(self):
        if self.flight:
            self.flight.over = True


def begin(put, about, log, kind, p, n):
    """A flight whose first film is there: the one that is being drawn ahead, with as many of its films as there are, or a new one."""
    f, until = Flight(put, about, log, n), time.monotonic() + (.4 if small() else 1.2)
    while home.getProperty('d.fly') == 'soon' and time.monotonic() < until:         # it is just being drawn: that is sooner there than anything begun here
        time.sleep(.02)
    old = home.getProperty('d.fly')
    home.clearProperty('d.fly')
    try:
        d = json.loads(old) if old else {}
        if (d.get('kind'), d.get('n'), d.get('at')) == (kind, n, p) and all(xbmcvfs.exists(x) for a, x in d['props'].items() if a[0] in 'vbc' and x):
            f.took, f.seen, f.have = [d['took']], list(d['seen']), {k for k in range(n) if d['props'].get('v%d' % k)}
            put(**d['props'])
            return f
    except (KeyError, TypeError, ValueError, AttributeError):
        pass
    if not still() and loaded():
        f.first(p)
    return f


class Search:
    """What do we watch tonight: finding it takes a few seconds, and all the while the camera flies through the films of the home. It lands on the first of those that were found; when nothing has come by then, under the golden moon."""
    def __init__(self, window, kind):
        self.window, self.on, self.target, self.ended, self.flight = window, False, None, 0, None
        self.halt = threading.Event()
        if still():
            return
        about, now = deep62.known(), home.getProperty('d.for')
        self.flight = begin(self.put, about, lambda t: xbmc.log('[Onyx] ' + t, xbmc.LOGINFO), kind, now, SHORT[0])
        self.way = around(kind, now, about)
        if len(self.way) > 2 and self.flight.have and self.flight.took[0] <= patience():
            self.on = True
            self.put(fly=1)

    def put(self, **k):
        try:
            for a, v in k.items():
                self.window.setProperty(a, str(v))
        except RuntimeError:            # the window was closed under it
            self.halt.set()

    def begin(self):
        if self.on:
            threading.Thread(target=self.run, name='OnyxFlight', daemon=True).start()

    def found(self, p):
        self.target = self.target or p

    def run(self):
        f, off = self.flight, time.monotonic() + PAUSE
        threading.Thread(target=load, name='OnyxLoad', daemon=True).start()         # (the film it lands on is drawn here)
        try:
            if f.rest(self.way, gone=self.halt.is_set) and not self.halt.wait(f.settle()):
                while not self.target and time.monotonic() < off and not self.halt.wait(.03):
                    pass
                self.put(roll=1)
                watched(SHORT[1], self.halt.is_set)
                off = time.monotonic()
                while not self.target and time.monotonic() < off + TURN and not self.halt.wait(.03):
                    pass
                if self.target and not self.halt.is_set():
                    self.land(f, max(off + TURN, time.monotonic() + .5))
                if f.n - 1 not in f.have and not self.halt.is_set():
                    f.draw(f.n - 1, GOLDEN[3:4])
                self.halt.wait(max(0, off + SHORT[1] - time.monotonic()))
        except Exception as e:
            f.log('flight ended: ' + type(e).__name__)
        self.on, self.ended = False, time.monotonic()
        self.put(fly='', flew=1)
        time.sleep(.4)
        f.clear()
        self.put(roll='')

    def land(self, f, until):
        """The film it is going to land on. A picture may be long in coming: it is fetched beside the flight, and what is not there in time has missed it."""
        job = threading.Thread(target=f.draw, args=(f.n - 1, [self.target]), name='OnyxLanding', daemon=True)
        job.start()
        while job.is_alive() and time.monotonic() < until and not self.halt.wait(.03):
            pass

    def skip(self, key=None):
        """Any key but the way back ends the flight, and does nothing else."""
        if not self.on:
            return key == 7 and time.monotonic() - self.ended < .3         # (the button under the window tells of the same press once more)
        if key in (9, 10, 92, 216):
            return False
        if key not in (0, 107):           # (a mouse that moved has not asked for anything)
            self.halt.set()
        return True

    def end(self):
        self.halt.set()
