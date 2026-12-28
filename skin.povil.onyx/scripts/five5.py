# -*- coding: utf-8 -*-
"""The world of the giants (Onyx 5). A little loop that lives as long as the home does; the drawing itself (draw5.py) is done by a thread of its own, on the viewer's device, once for every film.
Nobody prepares anything: whatever film or series comes into a row, a list or the ranking, today or in three years, is drawn when somebody comes near it. Until then the skin shows its poster as a tower in the same
place, its name in plain letters and its picture as the sky, so nothing is ever empty and nobody waits.
    label 871011        what the eye is on (Said): written by the skin, all of one moment
    five.s five.b five.w    the pictures (Art(fanart)) whose small figure, giant or world is ready: the skin looks there before it takes a file
    five.t, five.at     the name that stands in letters on the floor, and for what (the text of 871011): when the two are the same, it falls into its place
    five.n                  the pictures whose name stands ready in letters
    five.c, five.p      the colour of the light, strong and pale
    five.f                  what the floor shows of the name that stands there, where no film is (a channel, a tile, a question)
    five.gb five.gw five.gh (and the same with a 2)     in a window about one film, or about two: the giant, the world and its air, as files
    five.n1                 '1' while that name is going to fall: the skin does not have to write it
    five.gp0, five.gf0 ...  the picture of a channel, and the file in which it lies in the glass of a television
    five.outfor, five.outk, five.out1, five.out2, five.outp     for whom it is known when it can be seen well at home (or when its next episode comes): the thing of gold, what, when, 1 = only on the page
    five.outno                              the series of which there is nothing to say there on the home
    five.oa ... five.od     the pictures with somebody in them where the name of one that stands farther away would be written (see draw5.Film.over)"""
import _socket, collections, io, json, os, re, shutil, socket, threading, time, zlib
from urllib.parse import unquote
import xbmc, xbmcgui, xbmcvfs
import ask62              # (before anything is read)
import out5
from later62 import opener, picture
home, get = xbmcgui.Window(10000), xbmc.getInfoLabel
RING = 'special://skin/sounds/onyx/land.wav'
SHELF = 'https://onyx-films.pages.dev/raw'                # where the bare outlines lie: <address>/<name of the picture>.png
LIVE = 'https://onyx-films.pages.dev/cut'                 # where a picture nobody has met is cut, once for everybody.  It is asked only for whoever stands in the middle a while
DAILY = 25                # so many of those a day for one device
HERE = 'special://temp/onyx5/'
ROOT = xbmcvfs.translatePath(HERE)
DRAWN = 8                 # the way it is drawn: when that changes, everything is drawn again
COLOURED = 7              # 5.0.0: the same, but whoever stands beside the chosen one was in colour (draw5.stone)
MOST, FREE = 160, 250 << 20             # films that stay on the device (some 1.6 MB each), and what has to stay free for others
SAID, CUT = 'Control.GetLabel(871011)', '\u00a6'
ASK = '\n'.join('$INFO[%s]' % x for x in ('Window(home).Property(five.run)]$INFO[Window(home).Property(five.quit)', 'Window(home).Property(inf.seen)', SAID))          # all of it in one go: every single question waits for the screen, and one that is still waiting when Kodi closes holds it up
ART = ('DBType', 'UniqueID(tmdb)', 'Art(tvshow.fanart)', 'Art(fanart)', 'Art(tvshow.poster)', 'Art(poster)', 'TVShowTitle', 'Title', 'Label', 'Icon')
KEY = re.compile(r'^(?:movie|tvshow|episode|season|set)\d+$')
FILE = re.compile(r'.+_[sbthgwf]\.(?:png|jpg)$')          # (what is drawn here)
NAME = re.compile(r'^[A-Za-z0-9]{20,40}$')          # (a picture of TMDb's)
TAGS = re.compile(r'\[/?(?:COLOR|B|I|U|LIGHT|UPPERCASE|LOWERCASE|CAPITALIZE)\b[^\]]*\]|\s*(?:<<|>>)\s*')
ODD = re.compile('[\u0250-\u058f\u0600-\u1dff\u2e80-\ufb1c\ufb50-\ufe0f\ufe30-\uffee]')          # letters the skin's font does not have
ALL = 'btsw'             # whoever is in it steps out of the poster, in colour and in the light; the name comes down (until then it is written plainly); then the stone one, for when somebody else is chosen; then the sky and the floor
FOLDERS = 50              # a plain list: folders, add-ons
WHEN = re.compile(r'^(movie|tvshow|episode|season)(\d+)$')
LISTS = 50, 51            # the lists of the lists window: an add-on's channels may be in them
EPISODES = 55             # the list in which every one is an episode of the same series
SCREEN = 8896             # a window of Kodi's own about live television: the text itself says which list it has and whose sign is on
WINDOW = 8894             # a window that is about one film and knows no number of it: the player, a pause, the search for sources
SETS, OURS = {5041: 'tv', 5042: 'radio', 5043: 'tv'}, 5043                 # the lists in which every one stands there as a set; the viewer's own channels
ROOMS, ROOM = {'tv': (180, 215), 'radio': (180, 215)}, (200, 230)       # how high a name may be in front of them (one line, two)
TUBES = 12
HUES = {'red': .02, 'amber': .11, 'green': .36, 'teal': .50, 'blue': .60, 'violet': .75, 'rose': .90}
log = lambda t: xbmc.log('[Onyx] five: ' + t, xbmc.LOGINFO)


class Later(Exception):
    """Nobody could say yet who stands in the picture: its poster stands there meanwhile, and we ask again."""


class Mon(xbmc.Monitor):
    end = False

    def onNotification(self, sender, method, data):
        if method in ('System.OnQuit', 'System.OnRestart'):
            self.end = True
            home.setProperty('five.quit', '1')          # (another one of us may be starting just now: nobody tells it any more)


class Item:
    def __init__(self, v):
        kind, num, f1, f2, p1, p2, show, title, label = v[:9]
        self.key = kind + num
        self.fan = '%s %s' % (self.key, f2 or f1) if f2 or f1 else ''            # (as the skin asks for it)
        self.look, self.poster = f1 or f2, p1 or p2
        self.name = ' '.join(TAGS.sub(' ', show if kind in ('episode', 'season') and show else title or label).split())
        self.can = ALL if KEY.match(self.key) and self.fan else 't' if self.name else ''            # (a programme, a channel, a folder: its name comes down as well)
        if self.can == 't':
            self.look = self.look or self.poster
            self.key = 'name%d' % zlib.crc32((self.look + self.name).encode('utf8', 'replace'))
        self.good = bool(self.can)


class Thing:
    """No film: a channel, a tile, a question, the sign of a tab. Who stands there is of gold and came with the skin; its name and its floor are drawn."""
    can, fan, poster, glass = 'tf', '', '', None

    def __init__(self, what, world, name, glass=None):
        self.what, self.name, self.glass = what, ' '.join(TAGS.sub(' ', name).split()), glass
        self.stand(world)

    def stand(self, world):
        self.world, self.look = world, world + '-' + self.what
        self.key = 'name%d' % zlib.crc32((self.look + self.name).encode('utf8', 'replace'))
        self.good = bool(self.name and self.what and world)


class Title:
    """One episode: its own name, in the light of its series."""
    can, fan, poster, room = 't', '', '', (150, 168)

    def __init__(self, name, film):
        self.name, self.look = ' '.join(TAGS.sub(' ', name).split()), film.look if film else ''
        self.key = 'name%d' % zlib.crc32((self.look + 'episode' + self.name).encode('utf8', 'replace'))
        self.good = bool(self.name and self.look)


class Film(Item):
    """What such a window is about: it says a name, a picture and a poster. Who was drawn a moment ago at home is known by them."""
    def __init__(self, name, look, poster, have):
        self.name, self.look, self.poster, self.fan = ' '.join(TAGS.sub(' ', name).split()), look, poster, ''
        n = stem(look)
        l = [k for k, h in have.items() if h['of'] == n and h['n'] == self.name and KEY.match(k)] if look else []
        self.key = max(l, key=lambda k: len(have[k]['is'])) if l else 'name%d' % zlib.crc32((look + 'film' + self.name).encode('utf8', 'replace'))
        self.can = ALL if look else ''
        self.good = bool(self.name and look)


class Glass:
    """The picture of a channel, in the glass of its set; or that of a shortcut, in its plate."""
    can, name, fan, poster = 'g', '', '', ''

    def __init__(self, what, picture_):
        self.what, self.look, self.said = what, picture_, ('gold:tile' if what == 'tile' else '') + picture_          # (said: as the skin asks for it)
        self.key = 'glass%d' % zlib.crc32((what + picture_).encode('utf8', 'replace'))
        self.good = bool(picture_)


def on_air(label, about):
    """What a channel shows now, out of what its add-on writes (the list may be an hour old: then the one after it is on)."""
    from tv62 import far, told
    channel, on, hours, _, after = told(label, about)
    l = [(hours, on)] + [((a, b), n) for a, b, n in after]
    return next((n for h, n in l if h and far(*h) and n), on) or channel


def beside(row, ns, world, what=None, own=True):
    """The things in these places of a row: [(thing, glass or None)]. what: the list is one of Kodi's own"""
    own, what = own and bool(what) or row == OURS, what or SETS.get(row)
    ask = ('Label', 'Icon', 'Title' if own else 'Plot') if what else ('Label', 'Property(five)', 'Property(fivew)')
    out, none = [], xbmc.getLocalizedString(19055)
    for line in get('\n'.join(CUT.join('$INFO[Container(%d).ListItem(%d).%s]' % (row, n, a) for a in ask) for n in ns).replace('\r', '')).split('\n'):
        v = line.split(CUT)
        if len(v) != 3:
            continue
        if what:
            name = (v[2] if v[2] not in ('', none) else v[0]) if own else on_air(v[0], v[2])
            out.append((Thing(what, world, name), Glass(what, v[1])))
        elif v[1]:
            out.append((Thing(v[1], v[2], v[0]), None))
    return out


def places(row, ns):
    """What stands in these places of a row, asked in one go."""
    t = get('\n'.join(CUT.join('$INFO[Container(%d).ListItem(%d).%s]' % (row, n, a) for a in ART) for n in ns))
    out = []
    for line in t.split('\n'):
        v = line.split(CUT)
        out.append(made(v, row == FOLDERS) if len(v) == len(ART) else None)
    return out


def signs():
    """What a folder is called, and what of gold stands there: [[word, thing, world]]"""
    if not KNOWN:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kit', 'signs.json'), encoding='utf8') as f:
                KNOWN.extend(json.load(f))
        except (OSError, ValueError):
            KNOWN.append(['\n', 'folder', 'blue'])
    return KNOWN


KNOWN = []


def made(v, folder=False):
    """A film; or what is none (a shortcut, a folder, the next page): then something of gold stands there."""
    if 'העמוד הבא' in v[8] or v[8] == 'עוד...':
        return Thing('next', 'amber', 'העמוד הבא' if 'העמוד' in v[8] else 'עוד')
    if folder and not v[1] and v[8]:
        for word, thing, world in signs() if not v[9].startswith('http') else ():
            if word in v[8]:
                return Thing(thing, world, v[8])
    elif v[1] or v[4] or v[5] or not v[8]:
        return Item(v)
    if not v[9] or v[9].startswith('Default'):
        return Thing('folder', 'blue', v[8])
    return Thing('tile', '', v[8], Glass('tile', v[9]))


def stem(p):
    p = unquote(p[8:]) if p.startswith('image://') else p
    return os.path.splitext(p.rstrip('/').rsplit('/', 1)[-1])[0]


class Net:
    """The bare outlines are fetched ahead, three at a time, so the drawing never stands and waits for the network: whoever's outline is here first is drawn first."""
    def __init__(self, told):
        self.told, self.turn, self.end = told, threading.Condition(), False
        self.got, self.asked, self.late = collections.OrderedDict(), {}, {}         # got: b'' when nobody stands in the picture
        self.wish, self.lines, self.ask = [], {}, None
        self.off, self.mid, self.rest, self.hold, self.fails = set(), '', 0., 0., 0          # off: not on the shelf, nobody has cut them yet; mid: whoever stands in the middle; rest, hold: the cutter, the shelf is not asked before that

    def start(self):
        for k in range(3):
            threading.Thread(target=self.run, name='OnyxFiveNet%d' % k, daemon=True).start()

    def want(self, names):
        with self.turn:
            self.wish = names
            self.turn.notify_all()

    def has(self, n):
        return n in self.got

    def slow(self, n):
        """It takes a while: the name can stand there already, in the light of the picture alone."""
        return self.gone(n) or n in self.late or time.monotonic() - self.asked.get(n, 1e12) > 1.2

    def gone(self, n):
        """It will not come soon: its sky can stand there as well."""
        return n in self.off or time.monotonic() < self.hold

    def look(self, n):
        """The eye rests on it: worth a cut, if it has none."""
        if n != self.mid:
            with self.turn:
                self.mid = n
                self.turn.notify_all()

    def today(self, one=0):
        """How many this device has asked for today."""
        day, n, f = time.strftime('%Y%m%d'), 0, ROOT + 'live.json'
        try:
            with open(f, encoding='utf8') as g:
                d = json.load(g)
            n = int(d[1]) if d[0] == day else 0
        except (OSError, ValueError, TypeError, IndexError, KeyError):
            pass
        if one:
            n += one
            try:
                with open(f, 'w', encoding='utf8') as g:
                    json.dump([day, n], g)
            except OSError:
                pass
        return n

    def next(self):
        now, n = time.monotonic(), self.mid
        if LIVE and n in self.off and n not in self.asked and now >= max(self.rest, self.late.get(n, 0)):
            if self.today() < DAILY:
                self.asked[n] = now
                self.today(1)           # (counted before it is asked: a server that has a bad hour is not asked without end)
                return n, LIVE
            self.rest = now + 1800
        for n in self.wish if now >= self.hold else ():
            if n not in self.got and n not in self.off and n not in self.asked and now >= self.late.get(n, 0):
                self.asked[n] = now
                return n, SHELF
        return None, ''

    def run(self):
        while not self.end:
            try:
                self.one()
            except Exception as e:
                log('outlines: %s' % repr(e)[:90])
                time.sleep(1)

    def one(self):
        with self.turn:
            n, at = self.next()
            if n is None:
                self.turn.wait(5)
                return
        raw, code = None, 0
        try:
            if not self.ask:                    # (here, not at the start: it reads the certificates of the device)
                self.ask = opener(self.met)
            raw, code = self.load('%s/%s.png' % (at, n)), 200
        except Exception as e:
            code = getattr(e, 'code', 0)
            if code == 404 and (at == LIVE or not LIVE):
                raw = b''
            elif code == 404:
                self.off.add(n)             # (it stands as a tower until somebody looks at it)
            elif not self.end:
                log('outline later: %s' % repr(e)[:90])
        self.lines.pop(threading.current_thread().name, None)
        with self.turn:
            now = time.monotonic()
            self.asked.pop(n, None)
            if raw is not None:
                self.off.discard(n)
                self.late.pop(n, None)
                self.got[n] = raw
                while len(self.got) > 60:
                    self.got.popitem(False)
            elif code != 404:
                self.late[n] = now + 45
                if at == LIVE:              # enough new ones for today, or no way there
                    self.rest = now + (10800 if code in (429, 503) else 600)
            if at == SHELF:                 # no way to the shelf: that holds for everybody on it, and longer every time
                if code in (200, 404):
                    self.fails = 0
                elif now >= self.hold:
                    self.hold = now + min(600, 45 << min(self.fails, 4))
                    self.fails += 1
        self.told()

    def load(self, url):
        from urllib.request import Request
        until, got = time.monotonic() + 25, b''
        with self.ask.open(Request(url, headers={'User-Agent': 'Onyx'}), timeout=15) as r:
            long = r.headers.get('Content-Length') or ''
            while not self.end and time.monotonic() < until and len(got) < 600000:
                more = r.read1(32768)
                if not more:
                    if got[:8] != b'\x89PNG\r\n\x1a\n' or long.isdigit() and len(got) != int(long):          # (a page of words from a router, or half a picture)
                        raise ValueError('not an outline')
                    return got
                got += more
        raise ValueError('too slow')

    def met(self, line):
        self.lines[threading.current_thread().name] = line
        if self.end:                # Kodi was closed while the server was being reached
            self.cut(line)

    @staticmethod
    def cut(line):
        """Whoever listens to it wakes up at once."""
        try:
            socket.socket.shutdown(line, socket.SHUT_RDWR)
            if os.name == 'nt':                 # (Windows wakes nobody before it is closed)
                _socket.socket.close(line)
        except OSError:
            pass

    def stop(self):
        self.end = True
        with self.turn:
            self.turn.notify_all()
        for line in list(self.lines.values()):          # (Kodi waits for every thread when it closes)
            self.cut(line)


def whole(path, write):
    write(path + '.new')
    os.replace(path + '.new', path)


def lying():
    """The names of the pictures that lie there whole. The power goes in the middle of an evening: then the ones drawn last are there with nothing in them, or without their end.
    Each file is asked by itself: in the Python of Kodi for Windows os.scandir says 0 for the size of every file (5.0.0 threw all the pictures away at every start there)."""
    l = []
    for n in os.listdir(ROOT) if os.path.isdir(ROOT) else ():
        try:
            l.append((n, os.stat(ROOT + n)))
        except OSError:          # (gone meanwhile)
            pass
    late = max([s.st_mtime for _, s in l] or [0]) - 120
    return {n for n, s in l if s.st_size and (s.st_mtime < late or ends(n))}


def ends(name):
    tail = {'.png': b'IEND\xaeB`\x82', '.jpg': b'\xff\xd9'}.get(name[-4:])
    if not tail:
        return True
    try:
        with open(ROOT + name, 'rb') as f:
            f.seek(-len(tail), 2)
            return f.read() == tail
    except OSError:
        return False


class Work(threading.Thread):
    """Draws what is wanted, the most urgent first."""
    def __init__(self):
        threading.Thread.__init__(self, name='OnyxFive', daemon=True)
        self.lock, self.wake, self.end = threading.Lock(), threading.Event(), False
        self.todo, self.have, self.films, self.bad, self.news, self.worlds, self.near = [], {}, [], {}, 0, {}, set()
        self.net = Net(self.wake.set)
        try:
            with open(ROOT + 'have.json', encoding='utf8') as f:
                d = json.load(f)
            self.have = d['have'] if d['drawn'] in (DRAWN, COLOURED) else {}
            if d['drawn'] == COLOURED:
                for h in self.have.values():
                    if 's' in h['is'] and h.get('of'):
                        h.update({'is': h['is'].replace('s', ''), 'was': 's'})
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self.have = self.found(lying())
        for f in os.listdir(ROOT) if os.path.isdir(ROOT) else ():             # (an older drawing, or half a file from the day the power went)
            if FILE.match(f) and f.rsplit('_', 1)[0] not in self.have or f.endswith('.new'):
                try:
                    os.remove(ROOT + f)
                except OSError:
                    pass

    def found(self, there):
        """Whose pictures really lie there (a world is three files)."""
        of = {'w': ('_w.jpg', '_h.png', '_f.jpg'), 'f': ('_f.jpg',)}
        return {k: h for k, h in self.have.items() if all(k + n in there for p in h['is'] if p != 't' or not h.get('no') for n in of.get(p, ('_%s.png' % p,)))}

    def look(self, i):
        """Somebody may have emptied the folder (the Wizard can): then all of it is drawn once more."""
        h = i and self.have.get(i.key)
        p = h and next((p for p in h['is'] if p != 't' or not h.get('no')), '')
        if not p or os.path.isfile(ROOT + i.key + '_%s.%s' % (p, 'jpg' if p in 'wf' else 'png')):
            return
        there = lying()
        with self.lock:
            self.have = self.found(there)
            self.news += 1
        self.wake.set()

    def want(self, l):
        """l: [(Item, parts)], all of it, in the order in which it is needed"""
        with self.lock:
            first, now = {}, int(time.time())
            l = [(i, p) for i, p in l if i and i.good and (first.setdefault(i.key, i).look, first[i.key].name) == (i.look, i.name)]          # (one film with two pictures: the nearer one counts)
            self.todo, self.near = [(i, ''.join(q for q in p if q in i.can)) for i, p in l], set(first)
            for k in first:
                if k in self.have:
                    self.have[k]['t'] = now
            names = [stem(i.look) for i, p in self.todo if i.can == ALL and not all(self.ready(i, q) and q not in self.again(i) or q == 's' and self.coloured(i) for q in p)]
        self.net.want([n for n in names if SHELF and NAME.match(n)])
        self.wake.set()

    def ready(self, i, part):
        h = i and self.have.get(i.key)
        return bool(h and h['of'] == stem(i.look) and h['n'] == i.name and part in h['is'])

    def coloured(self, i):
        """Its small figure lies there as 5.0.0 drew it: it only has to lose its colours, and nothing has to be fetched for that."""
        h = i and self.have.get(i.key)
        return bool(h and h.get('was') and h['of'] == stem(i.look) and h['n'] == i.name and 's' not in h.get('u', ''))

    def again(self, i):
        """What was drawn before anybody knew who stands there. (It stays until the new one is done.)"""
        return self.have.get(i.key, {}).get('u', '')

    def next(self):
        with self.lock:
            todo, now = self.todo, time.time()
        for more in (False, True):
            for i, parts in todo:
                n = stem(i.look)
                there = i.can != ALL or not SHELF or not NAME.match(n) or self.net.has(n)
                for p in parts:
                    if now <= self.bad.get(i.key + p, 0) or self.ready(i, p) != more:
                        continue
                    if there and p in self.again(i) if more else there or p == 't' and self.net.slow(n) or p == 'w' and self.net.gone(n) or p == 's' and self.coloured(i):
                        return i, p
        return None

    def run(self):
        self.net.start()
        drew = 0
        while not self.end:
            self.wake.clear()
            x = self.next()
            if x is None:
                if self.films and not self.net.asked and time.monotonic() - drew > 7:           # nothing to draw for a while: what was at hand goes back to the device (two films and the tools are some 50 MB)
                    self.films = []
                    import draw5
                    draw5.HAVE.clear()
                self.wake.wait(1 if self.net.asked or self.films else 5)
                continue
            drew = time.monotonic()
            try:
                if not self.twin(*x):
                    self.one(*x)
            except Later as e:
                for p in 'sbw':
                    self.bad[x[0].key + p] = time.time() + 45
                log('%s later: %s' % (x[0].key, repr(e)[:120]))
            except Exception as e:
                k = x[0].key + x[1]
                self.bad[k] = time.time() + (600 if k in self.bad else 60)          # (the first time it may only have been the network)
                if isinstance(e, OSError):
                    try:
                        self.kept()
                    except OSError:
                        pass
                self.news += 1
                log('%s %s: %s' % (x[0].key, x[1], repr(e)[:150]))

    def outline(self, i):
        """Whoever stands in the picture. None: nobody does."""
        from PIL import Image
        n = stem(i.look)
        if i.can == 't' or not SHELF or not NAME.match(n):
            return None
        raw = self.net.got.get(n)
        if raw is None:
            raise Later('on its way')
        if not raw:
            return None
        try:
            im = Image.open(io.BytesIO(raw))
            im.load()
        except Exception as e:
            self.net.got.pop(n, None)
            self.net.late[n] = time.monotonic() + 45
            raise Later(repr(e)[:90])
        return im.convert('RGBA').getchannel('A') if im.mode in ('RGBA', 'LA', 'PA', 'P') else im.convert('L')

    def twin(self, i, part):
        """A series, its seasons and its episodes have one picture: what was drawn for one of them is there for the others."""
        n = stem(i.look)
        for k, h in list(self.have.items()):
            if i.can == ALL and k != i.key and part in h['is'] and h['of'] == n and h['n'] == i.name and not h.get('u') and KEY.match(k):
                for x in {'s': ('_s.png',), 'b': ('_b.png',), 't': () if h.get('no') else ('_t.png',), 'w': ('_w.jpg', '_h.png', '_f.jpg')}[part]:
                    whole(ROOT + i.key + x, lambda p: shutil.copyfile(ROOT + k + x, p))
                new = self.have.get(i.key)
                if not new or new['of'] != n or new['n'] != i.name:
                    new = {'of': n, 'n': i.name, 'is': '', 'c': h['c'], 'd': h['d']}
                new.update({q: h[q] for q in ('no', 'o') if q in h}, t=int(time.time()))
                if part == 's':
                    new.pop('was', 0)
                new['is'], new['u'] = new['is'].replace(part, '') + part, new.get('u', '').replace(part, '')          # (the mark goes as well: as long as it is there, next() asks for this part again at once, without end)
                with self.lock:
                    self.have[i.key] = new
                    self.news += 1
                return True
        return False

    def film(self, i, part):
        from PIL import Image
        import draw5
        for k, n, f in reversed(self.films):
            if k == (i.key, stem(i.look)) and n == i.name and (f.sure or part in 'tw' and not self.net.has(k[1])):
                return f
        if i.can == 'tf':
            f = self.place(i, draw5)
            self.films = self.films[-1:] + [((i.key, stem(i.look)), i.name, f)]
            return f
        t, cut, sure = time.monotonic(), None, True
        try:
            cut = self.outline(i)
        except Later:
            if part not in 'tw':
                raise
            sure = False                        # (its name can stand there already, and its sky)
        mid = time.monotonic()
        try:
            pic = Image.open(io.BytesIO(picture(i.look)))
            f = draw5.Film(pic, cut, i.name)
            f.room = getattr(i, 'room', None)
        except Exception:
            if i.can != 't':
                raise
            f = draw5.Film(Image.new('RGB', (64, 36), (90, 80, 66)), None, i.name)          # (nothing to take the light from: the warm one of the house)
        f.sure = sure
        if not f.mask and i.poster and sure and i.can != 't':             # nobody can stand there: then it is the poster, as high as a tower
            try:
                f.poster = Image.open(io.BytesIO(picture(i.poster)))
                f.poster.load()
            except Exception:
                f.poster = None
        self.films = [x for x in self.films[-1:] if x[0][0] != i.key] + [((i.key, stem(i.look)), i.name, f)]
        log('%s %s outline %.2fs, picture %.2fs' % (i.key, f.why or 'stands', mid - t, time.monotonic() - mid))
        return f

    def place(self, i, draw5):
        from PIL import Image
        if not self.worlds:
            self.worlds = worlds()
        t = xbmcvfs.translatePath('special://skin/media/povil/five/t/')
        h, c, deep, pale = self.worlds[i.world]
        rgb = lambda x: tuple(int(x[k:k + 2], 16) for k in (0, 2, 4))
        return draw5.Place(i.name, (h, rgb(c), rgb(deep), rgb(pale)), Image.open(t + 'w_%s.jpg' % i.world), Image.open(t + i.what + '_s.png').convert('RGBA').resize((620, 425)), ROOMS.get(i.what, ROOM))

    def tube(self, i):
        """A channel's picture as its set shows it."""
        from PIL import Image
        from tv62 import laid
        kit = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kit')
        with open(os.path.join(kit, 'glass.json'), encoding='utf8') as f:
            about = json.load(f)[i.what]
        im = Image.open(io.BytesIO(picture(i.look)))
        if im.width * im.height > 9000000:
            raise ValueError('too large')
        if im.format == 'JPEG':
            im.draft('RGB', (1024, 1024))
        t = time.monotonic()
        world = nearest(im) if i.what == 'tile' else ''
        im = laid(im, Image.open(os.path.join(kit, 'g_%s.png' % i.what)), about)
        whole(ROOT + i.key + '_g.png', lambda p: im.save(p, 'PNG', compress_level=1))
        with self.lock:
            self.have[i.key] = {'of': stem(i.look), 'n': '', 'is': 'g', 't': int(time.time()), 'w': world}
            self.news += 1
        self.kept()
        log('%s %.2fs' % (i.key, time.monotonic() - t))

    def faded(self, i):
        """-> True: the small figure of 5.0.0 has become a stone one."""
        import draw5
        from PIL import Image
        t, f = time.monotonic(), ROOT + i.key + '_s.png'
        try:
            with Image.open(f) as im:
                im = im.convert('RGBA')
            r, g, b = (x.tobytes() for x in im.split()[:3])
            if not r == g == b:         # (the power went before that was written down, or 5.0.0 was still there and wrote last: once is enough)
                im = draw5.stone(im)
                whole(f, lambda p: draw5.save(im, p, '_s.png'))
        except Exception as e:
            with self.lock:
                self.have[i.key].pop('was', 0)          # (not to be read: it is drawn like a new one)
            log('%s faded: %s' % (i.key, repr(e)[:120]))
            return False
        with self.lock:
            h = dict(self.have[i.key], o=draw5.over(im), t=int(time.time()))
            h.pop('was', 0)
            h['is'] = h['is'].replace('s', '') + 's'
            self.have[i.key] = h
            self.news += 1
        self.bad.pop(i.key + 's', None)
        self.kept()
        log('%s s faded %.2fs' % (i.key, time.monotonic() - t))
        return True

    def one(self, i, part):
        import draw5
        if part == 'g':
            os.makedirs(ROOT, exist_ok=True)
            return self.tube(i)
        if part == 's' and self.coloured(i) and self.faded(i):
            return
        t, f, slow = time.monotonic(), self.film(i, part), float(home.getProperty('five.slow') or 0)
        put = lambda im, n: whole(ROOT + i.key + n, lambda p: draw5.save(im, p, n))
        os.makedirs(ROOT, exist_ok=True)
        if part == 's':
            im = f.small()
            over = draw5.over(im)
            put(im, '_s.png')
        elif part == 'b':
            put(f.giant(), '_b.png')
        elif part == 'f':
            put(f.floor(), '_f.jpg')
        elif part == 't':
            im = f.name_()
            if im:
                put(im, '_t.png')
        else:
            put(f.sky(), '_w.jpg')
            put(f.air(), '_h.png')
            put(f.floor(), '_f.jpg')
        if slow:                        # (a check that wants to see how a slow box feels)
            time.sleep(slow * (time.monotonic() - t))
        hexa = lambda c: 'FF%02X%02X%02X' % draw5.ints(c)
        h = self.have.get(i.key)
        if not h or h['of'] != stem(i.look) or h['n'] != i.name:
            h = {'of': stem(i.look), 'n': i.name, 'is': '', 'c': hexa(f.c), 'd': hexa(f.deep)}
        h = dict(h, t=int(time.time()), u=h.get('u', '').replace(part, '') + ('' if f.sure else part))          # (u: in the light of the picture alone, see again())
        if f.sure:
            h.update(c=hexa(f.c), d=hexa(f.deep))
        if part == 't':
            h.pop('no', 0)
            if not im:
                h['no'] = 1             # letters nobody has cut: the skin writes this name itself
        if part == 's':
            h['o'] = over
            h.pop('was', 0)
        h['is'] = h['is'].replace(part, '') + part
        with self.lock:
            self.have[i.key] = h
            self.news += 1
        self.bad.pop(i.key + part, None)
        self.kept()
        log('%s %s %.2fs' % (i.key, part, time.monotonic() - t))

    def kept(self):
        """What was looked at longest ago goes when there is too much of it."""
        have = dict(self.have)
        try:
            tight = shutil.disk_usage(ROOT).free < FREE
        except OSError:
            tight = False
        gone = []
        for l in ([k for k in have if KEY.match(k)], [k for k in have if not KEY.match(k)]):         # films; names and channels
            most = max(24, min(MOST, len(l) - 4)) if tight else MOST
            gone += sorted((k for k in l if k not in self.near), key=lambda k: have[k].get('t', 0))[:max(0, len(l) - most)]
        for k in gone:
            for n in ('_s.png', '_b.png', '_t.png', '_h.png', '_g.png', '_w.jpg', '_f.jpg'):
                try:
                    os.remove(ROOT + k + n)
                except OSError:
                    pass
            with self.lock:
                self.have.pop(k, None)
        text = json.dumps({'drawn': DRAWN, 'have': self.have}, separators=(',', ':')).encode('utf8')

        def write(p):
            with open(p, 'wb') as f:
                f.write(text)
        whole(ROOT + 'have.json', write)

    def stop(self):
        self.end = True
        self.net.stop()
        self.wake.set()


def light_up(near, work):
    """The plates whose picture has come stand in its light from now on."""
    n = 0
    for i in near:
        if isinstance(i, Thing) and not i.world:
            if work.ready(i.glass, 'g'):
                i.stand(work.have[i.glass.key].get('w') or 'steel')
            elif work.bad.get(i.glass.key + 'g', 0) > time.time():          # (its picture is not to be had)
                i.stand('steel')
            n += bool(i.world)
    return n


def worlds():
    """The light of every world of gold: {its name: [hue, strong, deep, pale]}"""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kit', 'things.json'), encoding='utf8') as f:
        return json.load(f)['worlds']


def nearest(im):
    """In the light of which world a picture looks at home: the one whose colour is the strongest in it."""
    a = im.convert('RGBA').resize((48, 48)).tobytes()
    bins = [0.] * 24
    for k in range(0, len(a), 4):
        r, g, b, o = a[k:k + 4]
        hi, lo = max(r, g, b), min(r, g, b)
        if o < 90 or hi < 46 or hi - lo < .22 * hi:
            continue
        d = float(hi - lo)
        h = (((g - b) / d) % 6 if hi == r else (b - r) / d + 2 if hi == g else (r - g) / d + 4) / 6.
        bins[int(h * 24) % 24] += d / hi * hi / 255.
    if sum(bins) < 70:              # (black, white, grey)
        return 'steel'
    h = (bins.index(max(bins)) + .5) / 24
    far = lambda x: min(abs(x - h), 1 - abs(x - h))
    return min(((far(at), w) for w, at in HUES.items()))[1]


class Tubes:
    """Which channel's picture lies in which of the places the skin looks at."""
    def __init__(self, tell):
        self.tell, self.at = tell, {}

    def show(self, l):
        """l: [(picture, file)], the nearest first"""
        want = dict(l[:TUBES])
        for p, file in want.items():
            if p in self.at:
                continue
            k = next((k for k in range(TUBES) if k not in self.at.values()), None)
            if k is None:
                old = next(p for p in self.at if p not in want)
                k = self.at.pop(old)
            self.tell('gp%d' % k, '')
            self.tell('gf%d' % k, file)
            self.tell('gp%d' % k, p)
            self.at[p] = k


class Told:
    """The home's properties, written only when they change."""
    def __init__(self):
        self.was = {}

    def __call__(self, k, v):
        if self.was.get(k) != v:
            self.was[k] = v
            home.setProperty('five.' + k, v)


def wide():
    """Is the screen wider than a television (a phone)? The skin keeps the answer: the next start is right from the first picture."""
    r = xbmcgui.getScreenWidth() / float(xbmcgui.getScreenHeight() or 1)
    w = 'b' if r > 1.95 else ''
    if get('Skin.String(Wide5)') != w:
        xbmc.executebuiltin('Skin.SetString(Wide5,%s)' % w if w else 'Skin.Reset(Wide5)')


AHEAD = []


def early(titles):
    """titles: the films of the home's first row, as they will be handed to Kodi (wake12.py). Told at once: whose figure, giant and world lie here."""
    work, tell, known = Work(), Told(), {}
    for t in titles:
        tag = t.getVideoInfoTag()
        i = made([tag.getMediaType(), tag.getUniqueID('tmdb')] + [t.getArt(a) for a in ('tvshow.fanart', 'fanart', 'tvshow.poster', 'poster')] + [tag.getTVShowTitle(), tag.getTitle(), t.getLabel(), t.getArt('icon')])
        if isinstance(i, Item) and i.good:
            known[i.fan or i.key] = i
    for p in 'sbw':
        tell(p, '\n'.join(i.fan for i in known.values() if work.ready(i, p)))
    tell('n', '\n'.join(i.fan for i in known.values() if i.fan and work.ready(i, 't') and not work.have[i.key].get('no')))
    AHEAD.append((work, tell, known))


def main():
    me, mon = '%.6f' % time.time(), Mon()          # (first the ear, then the word: whoever ran before us goes when it hears the word)
    home.setProperty('five.run', me)
    if home.getProperty('five.quit'):
        return
    wide()
    if get('Skin.String(Stuck5Learn)') and not home.getProperty('five.lighter'):          # (Kodi was closed while stuck5.py looked for a lighter file)
        xbmc.executebuiltin('Skin.Reset(StudioLearn43)')
        xbmc.executebuiltin('Skin.Reset(Stuck5Learn)')
    home.setProperty('five.ver', get('$INFO[System.AddonVersion(skin.povil.onyx)]'))          # (the home starts nobody else while we are here, unless the skin was updated)
    try:
        loop(me, mon)
    finally:
        if home.getProperty('five.run') == me:
            home.clearProperty('five.run')


def ring():
    """The sound of a name that comes to stand (it begins with the fall: sound5.py). Kodi itself is silent while something plays and when its own sounds are off; here also at night, and for whoever switched it off."""
    if os.path.isfile(xbmcvfs.translatePath(RING)) and not xbmc.getCondVisibility('Skin.HasSetting(Onyx5Quiet) | Skin.HasSetting(Night5)'):
        xbmc.playSFX(RING)


def loop(me, mon):
    work, tell, known = AHEAD.pop() if AHEAD else (Work(), Told(), {})
    tubes, sets, light = Tubes(tell), [], worlds()
    work.start()
    slow = float(home.getProperty('inf.slow') or 1)         # (when the skin is filmed, everything takes longer)
    said, at, here, near, since, seen, fell, last, heard, tick, row, plan, looked = '', None, None, [], 0, -1, '', '', 0, 0, 0, [], time.monotonic()
    odd, fresh, seen_, plays, cast = [], False, home.getProperty('inf.seen'), False, []
    outs, asked, old, cast_of = out5.Out(log), None, False, ''
    tell('at', '')
    tell('t', '')
    while not mon.abortRequested() and not mon.end:
        try:
            before, tick = tick, time.monotonic()
            run, open_, s = (get(ASK) + '\n\n').split('\n')[:3]
            if run != me:           # (Kodi closing adds a 1 to it)
                break
            if tick - looked > 2:          # (a phone that was turned)
                looked = tick
                if xbmc.getSkinDir() != 'skin.povil.onyx':          # (another skin was chosen in Kodi's settings: nobody looks at us any more)
                    break
                wide()
                work.look(here)
            now = max(before, time.monotonic() - .08)         # (it changed some time since we last looked)
            v = s.split(CUT)
            if s != last:
                last, heard = s, now
            if s != said and len(v) > 5 and v[1].isdigit() and (said or now - heard > .35):             # (at the start the skin itself first looks for its place)
                row, gold = int(v[1]), len(v) > 8 and v[7]
                spot = v[1:4] if row < 8000 else v[:6]          # (a question, a sign: no list has them)
                if spot != at:
                    since = now
                said, at = s, spot
            else:
                gold = None
            if gold is not None and v[0] == 'page':          # the page of one film: who it is stands in the text itself
                gold, sets, row = None, [], int(v[1])
                here = Item(v[7:17]) if len(v) > 16 else None
                near = [here] + [i for i in places(int(v[4]), (0, 1, 2, 3, -1)) if i]
                work.want([(here, ALL)] + [(i, 's') for i in near[1:]] + [(i, 'tbw') for i in near[1:3]])
                for i in near:
                    if i and i.good:
                        known.pop(i.fan or i.key, None)
                        known[i.fan or i.key] = i
                fresh = True
            if gold is not None:
                plays = row == WINDOW and v[2] == 'see'          # (while a film plays nothing is drawn: the device has its hands full)
            if gold is not None and row == WINDOW:
                gold, sets = None, []
                cast = [Film(v[k], v[k + 1], v[k + 2], dict(work.have)) for k in range(3, len(v) - 2, 3)]          # (who may be next stands behind the one it is about: they are drawn meanwhile)
                here = cast[min(int(v[2][4:]) if v[2][4:].isdigit() else 0, len(cast) - 1)]
                near = [here] + [f for f in cast if f is not here]
                work.want([] if plays else [(here, ALL)] + [(f, 'b') for f in near[1:2]] + [(f, ALL) for f in near[1:]])
                for k, f in enumerate(cast[:2]):
                    n, told = ('', '2')[k], CUT.join(v[3 + 3 * k:5 + 3 * k])
                    if tell.was.get('gfor' + n) != told:
                        tell('gis' + n, '')
                        tell('gk' + n, f.key)
                        tell('gfor' + n, told)
                fresh = True
            elif gold is not None and cast:          # (that window is closed: nobody in it any more)
                cast = []
                for n in ('', '2'):
                    for p in ('gfor', 'gis', 'gb', 'gw', 'gh'):
                        tell(p + n, '')
            if gold is not None and row == EPISODES:
                gold, sets = None, []
                film = places(row, (0,))[0]
                if isinstance(film, Item) and film.key.startswith('episode'):          # (behind all of them stands the series)
                    film.key = 'tvshow' + film.key[7:]
                    film.fan = 'tvshow' + film.fan[7:]
                others = [] if xbmc.getCondVisibility('Skin.HasSetting(StudioPrivacy)') else get('\n'.join('$INFO[Container(%d).ListItem(%d).Title]' % (row, n) for n in (1, -1, 2))).split('\n')
                here = Title(v[5], film)
                near = [here, film]
                work.want([(here, 't'), (film, 'swb')] + [(Title(n, film), 't') for n in others if n])
                if film and film.good:
                    known[film.fan or film.key] = film
                fresh = True
            if gold:                # no film: a set, a tile, a question
                name = 'חיפוש חדש' if 'NEW חיפוש' in v[5] else v[5]
                l = beside(row, (0, -1, 1, -2, 2, -3, 3, -4, 4), v[8], v[7], False) if row in LISTS else beside(row, (0, -1, 1, -2, 2, -3, 3, -4, 4), v[8]) if row < 8000 else beside(int(v[4]), (0, 1, -1, 2, -2, 3), v[8], v[7]) if row == SCREEN and v[4].isdigit() else []
                if (row in SETS or row in LISTS) and l and not name:
                    name = l[0][0].name
                here, sets = Thing(v[7], v[8], name), [g for g in ([Glass(v[7], v[6])] if row == SCREEN else []) + [g for _, g in l] if g and g.good]
                if row in LISTS:          # (there every picture says of itself in what it stands)
                    for g in sets:
                        g.said = 'gold:' + g.what + g.look
                near = [here]
                work.want([(here, 't'), *((g, 'g') for g in sets[:3]), (here, 'f'), *((g, 'g') for g in sets[3:]), *((t, 'tf') for t, _ in l[1:3])])
                if v[8] in light:
                    tell('p', 'FF' + light[v[8]][1])
                    tell('c', 'FF' + light[v[8]][2])
                fresh = True
            elif gold is not None:
                sets = []
                near = places(row, (0, -1, 1, -2, 2, -3, 3, -4, 4, -5, 5)) if row not in LISTS or v[3] not in ('', '0') else [Thing('folder', 'blue', 'הרשימה ריקה')]         # (to the left is where most people go)
                here = near[0]
                order = [(here, ALL)] + [(i, 's') for i in near[1:5]] + [(i, 'tbw') for i in near[1:3]] + [(i, 's') for i in near[5:9]] + [(i, 'tbw') for i in near[3:5]]
                for r in (int(x) for x in v[4].split(',') if x.isdigit()):          # the rows below and above, as they stand there
                    l = places(r, (0, -1, 1, -2, 2, -3, 3))
                    near += l
                    order += [(l[0], ALL)] + [(i, 's') for i in l[1:]]
                sets = [i.glass for i in near if isinstance(i, Thing) and i.glass and i.glass.good]
                if sets:                    # (a plate first: from its picture it is known in what light it stands)
                    order = [(g, 'g') for g in sets[:1]] + [(here, 'tf')] + [(g, 'g') for g in sets[1:]] + order
                elif isinstance(here, Thing):
                    order.insert(0, (here, 'tf'))
                plan = order + [(i, 's') for i in near[9:11]]
                light_up(near, work)
                work.want(plan)
                for i in near:
                    if i and i.good:
                        known.pop(i.fan or i.key, None)
                        known[i.fan or i.key] = i
                for k in list(known)[:-60]:
                    known.pop(k)
                fresh = True
            if open_ != seen_:       # the opening is over, the range comes up: its name waits for that
                seen_, since = open_, now
                if not seen_:                           # (it plays once more: nothing stands there yet)
                    fell = ''
                    tell('at', '')
                    tell('t', '')
            still = now - since if seen_ else 0
            if row == 8898 and cast_of != said and still > .2:          # the page of a film: which of the three on it (3: whoever made it) are called by letters the skin's font does not have
                cast_of = said
                tell('y', ''.join(str(k) for k, n in enumerate(get('\n'.join(['$INFO[Container(50).ListItemAbsolute(%d).Label]' % k for k in range(3)] + ['$INFO[ListItem.Director]'])).split('\n')) if ODD.search(n)))
            if sets and (fresh or work.news != seen):
                tubes.show([(g.said, HERE + g.key + '_g.png') for g in sets if work.ready(g, 'g')])
                if light_up(near, work):
                    work.want(plan)
                    fresh = True
            if row < 8000 and isinstance(here, Thing) and (row == FOLDERS or here.what in ('tile', 'next', 'folder')) and (fresh or work.news != seen):
                w = here.world or 'steel'
                tell('wd', w)
                tell('p', 'FF' + light[w][1])
                tell('c', 'FF' + light[w][2])
            if fresh or work.news != seen:          # who is ready.  What was drawn for the one in the middle while the range was moving waits until it stands
                fresh, seen = False, work.news
                for p in 'sbw':
                    l = [i.fan for i in known.values() if work.ready(i, p)]
                    if still < .75 * slow and here and here.fan in l and here.fan not in tell.was.get(p, '').split('\n'):
                        l.remove(here.fan)
                        fresh = True
                    tell(p, '\n'.join(l))
                tell('n', '\n'.join(i.fan for i in known.values() if i.fan and work.ready(i, 't') and not work.have[i.key].get('no')))          # (its letters are about to fall: nobody has to write the name meanwhile)
                tell('x', '\n'.join(i.fan for i in known.values() if i.fan and ODD.search(i.name or '')))
                for p in 'abcd':        # on whom the names of others would be written
                    tell('o' + p, '\n'.join(i.fan for i in known.values() if i.can == ALL and work.ready(i, 's') and p in work.have[i.key].get('o', '')))
                for n, f in zip(('', '2'), cast):
                    for q, p, e in (('gw', 'w', '_w.jpg'), ('gh', 'w', '_h.png'), ('gb', 'b', '_b.png')):          # (each in one word, so one picture goes over into the next)
                        tell(q + n, HERE + f.key + e if work.ready(f, p) else '')
                    tell('gis' + n, ''.join(p for p in ALL if work.ready(f, p)))
                l = [i for i in near[:2] if i and work.ready(i, 'w')]
                if l or isinstance(here, Thing) and here.world:          # the sky that stays while the next window is on its way
                    tell('sky', HERE + l[0].key + '_w.jpg' if l else 'povil/five/t/w_%s.jpg' % here.world)
                    tell('hz', HERE + l[0].key + '_h.png' if l else 'povil/five/t/h_%s.png' % here.world)
                h = here and work.have.get(here.key)
                ok = isinstance(here, (Thing, Title)) and here.good and (not h or not h.get('no')) and work.bad.get(here.key + 't', 0) < time.time()
                tell('n1', '1' if ok else '')
                tell('odd', '1' if here and ODD.search(here.name or '') else '')          # (Kodi's own font writes it: names8.py)
                tell('f', HERE + here.key + '_f.jpg' if ok and work.ready(here, 'f') else '')
                if h and h['of'] == stem(here.look):
                    tell('c', h['d'])
                    tell('p', h['c'])
            if here and said != fell and still > .30 * slow and work.ready(here, 't') and not work.have[here.key].get('no'):       # the range stands: the name falls into its place
                p = HERE + here.key + '_t.png'
                if tell.was.get('t') != p:
                    fell = ''                               # (from here on the letters are this one's: whoever goes back to the one before in this very moment must not find them over it)
                    tell('at', '')
                    tell('t', p)
                    mon.waitForAbort(.12 * slow)            # (a moment to load it)
                if get(SAID) == said:
                    tell('at', said)
                    fell = said
                    ring()
            if LIVE and type(here) in (Item, Film) and still > 1.2 * slow:          # looked at for a while: worth a cut, if nobody has met it yet
                work.net.look(stem(here.look))
            k = WHEN.match(here.key) if type(here) is Item and still > .9 * slow else None          # when it comes home, when the next episode comes
            k = k and ('movie' if k.group(1) == 'movie' else 'tvshow') + k.group(2)
            if k and k != asked and k.startswith('movie'):          # (of an old film there is nothing to say)
                y = get('ListItem.Year' if row > 8000 else 'Container(%d).ListItem.Year' % row)
                old = y.isdigit() and int(y) < time.localtime().tm_year - 1
            else:
                old = old and k == asked
            if k != asked or k and outs.day != time.strftime('%j'):
                asked = k
                tell('outfor', '')
                outs.want('' if old else k or '')
            tell('outno', here.fan if k and k[0] == 't' and outs.now[0] == k and (not outs.now[1] or outs.now[1][3]) else '')          # (nothing to say on the home: then the home's own line about the next episode may)
            if k and not old and outs.now[0] == k and tell.was.get('outfor') != here.fan and outs.now[1]:
                for n, x in zip(('outk', 'out1', 'out2', 'outp'), outs.now[1]):
                    tell(n, '1' if x is True else x or '')
                tell('outfor', here.fan)
            mon.waitForAbort(.03 if still < 1.5 * slow else .08 if still < 6 else .4 if plays else .15)
        except Exception as e:
            if repr(e) not in odd and len(odd) < 8:
                odd.append(repr(e))
                log(repr(e)[:200])
            mon.waitForAbort(.3)
    work.stop()
    outs.stop()


if __name__ == '__main__':
    main()
