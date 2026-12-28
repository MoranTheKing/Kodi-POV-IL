# -*- coding: utf-8 -*-
"""Who stands in front of the picture, for the film the screen is on. A little loop that lives as long as the home does; it only reads one label and copies small files.
    d.for, d.side, d.w, d.col   the picture it speaks of, where there is room to write, how much of it, the colour of the light
    d.m, d.cu                   where the camera stands for it, and the side on which the picture ends before the window does
    d.n, d.meta, d.ep           how large the film's name can be written there, its line of details and its episode, cut to what fits
    d.p<k>, d.q<k>, d.k         the last pictures somebody was cut out of, and the newest of them
    d.ask                       pictures another window wants to have ready, one in a line
    d.c<n>, d.w<list>           the pictures in the open tab's row number n whose small ones are ready, and the one for a tile on the wall of places
    d.s0 .. d.s2, d.s, d.sl     the sources found so far (4K, 1080p, 720p, all of them) and what is still going on
    d.o_live, d.o_radio         the place the golden television stands in, or the radio: when it is d.k as well, what is on is seen on its glass
    d.l0 .. d.l4, d.f0 .. d.f4  pictures that stand in a hall of their own light instead of filling the window, and their form (see form in later62.py)
    d.a.*, d.nm, d.nf           what a channel is showing, and names without an add-on's colours (Air in tv62.py)"""
import json, os, re, shutil, threading, time
from urllib.parse import unquote
import xbmc, xbmcgui, xbmcvfs
import ask62              # (before anything is read)
home = xbmcgui.Window(10000); get = xbmc.getInfoLabel
from later62 import LINE, Later, picture
from tv62 import Air, Tuned, guided
from wait62 import arrived
from wall62 import menu, told
SERVER = 'https://onyx-films.pages.dev/cut'           # where new films are cut; empty: they stay in their window
SHELF = 'https://onyx-films.pages.dev/shelf'          # where the outlines of the films in index.json lie ready; empty: only those on the device step out
FILMS = xbmcvfs.translatePath('special://skin/media/povil/deep/films/')           # the most watched ones come with the skin
ROOT = xbmcvfs.translatePath('special://profile/addon_data/skin.povil.onyx/deep/'); OWN = xbmcvfs.translatePath('special://skin/media/povil/deep/own/'); SAID = 'Control.GetLabel(7770)'; SLOTS = 16; GOLD = 'FFF6CF8B'
CARDS = xbmcvfs.translatePath('special://temp/onyx/')         # (Kodi keeps a second copy of every picture it shows from the profile, but not of these)
ROWS = {'movies': range(5011, 5018), 'tv': range(5021, 5028), 'israeli': range(5031, 5034), 'kids': range(5051, 5057), 'favourites': range(5061, 5069), 'hub': range(5091, 5100), 'continue': range(5101, 5104)}


def stem(p):
    if p.startswith('image://'):
        p = unquote(p[8:])
    return os.path.splitext(p.rstrip('/').rsplit('/', 1)[-1])[0]


try:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'letters.json'), encoding='utf8') as f:
        WIDE = json.load(f)             # how wide the skin's letters are, in thousandths of their height
except (OSError, ValueError, NameError):
    WIDE = {}
SIZES, ROOM = (104, 76, 58, 44), 740
TUBES = ('o_live', 'o_radio')
TALL = 5


def long(text, px):
    return sum(WIDE.get(c, 600) for c in text) * px / 1000.


def lines(text, px):
    n, now = 1, ''
    for word in text.split():
        both = (now + ' ' + word).strip()
        if long(word, px) > ROOM:
            return 99
        if long(both, px) > ROOM:
            n, both = n + 1, word
        now = both
    return n


def large(label):
    """'200|the name' -> 1 to 4: the largest letters in which the whole name fits into that height."""
    high, _, name = label.partition('|')
    for n, px in enumerate(SIZES, 1):
        if lines(name, px * 1.02) * px * 1.47 <= int(high or 0) + 4:
            return str(n)
    return str(len(SIZES))


def fits(line, room):
    """Year, genres, length, age: when it is too long the last genres go, one after the other."""
    parts = line.split('  \u2022  ')
    at = next((i for i, x in enumerate(parts) if ' / ' in x), None)
    while at is not None and ' / ' in parts[at] and long('  \u2022  '.join(parts), 28) > room:
        parts[at] = parts[at].rsplit(' / ', 1)[0]
    return '  \u2022  '.join(parts)


def room(label, line):
    """'603|the text' -> the text and how wide it may be; without a number that depends on who stands beside it."""
    m = re.match(r'(\d+)\|', label)
    return (label[m.end():], int(m[1])) if m else (label, (740, 640, 560)[int((line or '00')[1])])


def short(line, room=548, px=27):
    """Year, kinds, length, in a narrow place: when it is too long the last kinds go first, and only then its end."""
    dot = '  \u00b7  '
    parts = [x.strip() for x in line.split('\u00b7') if x.strip()]
    if long(dot.join(parts), px) > room:
        parts = [x.split(' (')[0] for x in parts]
    while long(dot.join(parts), px) > room:
        at = next((i for i, x in enumerate(parts) if ' / ' in x), None)
        if at is None:
            break
        parts[at] = parts[at].rpartition(' / ')[0].strip()
    return cut(dot.join(parts).replace('  /  ', ' / '), room, px)


def cut(line, room, px):
    """Whole words, and three dots when something is missing."""
    whole = line
    while long(line, px) > room and ' ' in line:
        line = line.rsplit(' ', 1)[0].rstrip(' \u00b7-:,')
    return line if line == whole else line + '\u2026'


def episode(line, room):
    """Season, episode, its name: without the date, the series and the number which some add-ons write into the name once more."""
    line = re.sub(r'\[/?(?:COLOR[^\]]*|B|I)\]', '', line).strip()          # (Kodi hands it over without the blank: [COLORcyan])
    head, dot, name = line.lstrip('*').partition('  \u00b7  ')
    if line[:1] == '*':                 # its details are hidden
        dot, line = '', head
    if dot:
        name = re.sub(r'^\[?\d{1,4}[-./]\d{1,2}[-./]\d{1,4}\]?\s*', '', name)
        again = re.search(r'\b(?:S\d{1,2}E\d{1,3}|\d{1,2}x\d{1,3})\s*[-:\u00b7]\s*(.+)$', name, re.I)
        name = (again[1] if again else name).strip()
        line = head if re.fullmatch(r'(?:פרק|Episode)\s*\d+', name) or not name else head + dot + name
    return cut(line, room, 29)


def counted(text):
    """What the add-on writes while it looks for sources -> ([4K, 1080p, 720p], all, what is still going on), or None when it says something else."""
    rows = [x.strip() for x in re.split(r'\[CR\]|\n', re.sub(r'\[/?(?:COLOR|B|I)\b[^\]]*\]', '', text)) if x.strip()]
    n, found = {}, False
    for row in rows:
        for what, k in re.findall(r'\b(4K|1080p|720p|SD)\s*:\s*(\d+)', row):
            n[what] = n.get(what, 0) + int(k)
            found = True
    if not found:
        return None
    last = '' if re.search(r'\b(?:4K|SD)\s*:', rows[-1]) else rows[-1]
    names = [x for x in last.partition(':')[2].split(',') if re.search('[A-Za-z]', x)]
    still = '\u05d1\u05d5\u05d3\u05e7\u05d9\u05dd \u05de\u05d4 \u05d0\u05e4\u05e9\u05e8 \u05dc\u05e0\u05d2\u05df \u05de\u05d9\u05d3' if 'ebrid' in last else '' if not names else '\u05e2\u05d5\u05d3 \u05de\u05d7\u05db\u05d9\u05dd \u05dc\u05d0\u05ea\u05e8 \u05d0\u05d7\u05d3' if len(names) == 1 else '\u05e2\u05d5\u05d3 \u05de\u05d7\u05db\u05d9\u05dd \u05dc\u05be%d \u05d0\u05ea\u05e8\u05d9\u05dd' % len(names)
    return [n.get(k, 0) for k in ('4K', '1080p', '720p')], sum(n.values()), still


def known():
    """The films, and the objects the skin brings along: name -> side, room, somebody there, colour."""
    out = {}
    for f in (ROOT + 'more.json', ROOT + 'index.json', FILMS + 'index.json', OWN + 'index.json'):
        try:
            with open(f, encoding='utf8') as f:
                out.update({k: r for k, r in json.load(f).items() if isinstance(r, str) and LINE.match(r)})
        except (OSError, ValueError, AttributeError):       # (a file that was cut off, or holds something else)
            pass
    return out


def better(items):
    """Suggestions of another list (kind, num, bg) with the pictures the stage is made for: large enough, and when nobody has prepared this picture but somebody steps out of another one of the same film, that one."""
    try:
        with open(FILMS + 'index.json', encoding='utf8') as f, open(FILMS + 'ids.json', encoding='utf8') as g:
            about = json.load(f)
            of = {i: s for s, i in zip(about, json.load(g)) if i and about[s][2] == '1'}
    except (OSError, ValueError, TypeError, IndexError):
        return items
    for d in items:
        p = d.get('bg') or ''
        if 'image.tmdb.org/t/p/' in p:
            s = of.get(d.get('kind', ' ')[0] + str(d.get('num')))
            if s and about.get(stem(p), '000')[2] != '1':
                p = p.rpartition('/')[0] + '/' + s + '.jpg'
            d['bg'] = p.replace('/w780/', '/w1280/')
    return items


class Mon(xbmc.Monitor):
    end = False       # a script of a skin is not told to stop, so it listens for the goodbye itself

    def onNotification(self, sender, method, data):
        if method in ('System.OnQuit', 'System.OnRestart'):
            self.end = True
            xbmcgui.Window(10000).setProperty('five.quit', '1')


def where(s):
    """The folder this outline is in, or None when it is not on the device."""
    return next((d for d in ((OWN,) if s.startswith('o_') else (ROOT, FILMS)) if os.path.exists(os.path.join(d, s + '.png'))), None)


def near():
    """The pictures next to the one the eye rests on: they are fetched before anybody gets there."""
    c, out = get('System.CurrentControlID'), []
    for i in (1, -1, 2) if c.isdigit() else ():
        x = 'Container(%s).ListItem(%d).' % (c, i)
        p = get(x + 'Art(tvshow.fanart)') or get(x + 'Art(fanart)')
        if 'kan.org.il' in p and 'width=1280' in p:         # (an address that is not there any more: see inf.KAN)
            p = get(x + 'Art(thumb)')
        if p:
            out.append(p)
    return out


def icons():
    """The signs of the channels beside this one."""
    c = get('System.CurrentControlID')
    return [x for x in get('\n'.join('$INFO[Container(%s).ListItem(%d).Icon]' % (c, i) for i in (-2, 2, -1, 1))).split('\n') if x.strip()] if c.isdigit() else []


def steps_out(k, p):
    """The one in this place comes to the front. What is on the glass of a television comes with it, in the same moment."""
    if stem(p) in TUBES:
        home.setProperty('d.' + stem(p), str(k))
    home.setProperty('d.k', str(k))


class Posters:
    """Pictures that stand there as they are: posters most of all.  A few places that go round, and the one on the screen keeps its own."""
    def __init__(self):
        self.known, self.held, self.order = {}, [None] * TALL, list(range(TALL))

    def put(self, p, now=None):
        k = self.held.index(p) if p in self.held else next(k for k in self.order if self.held[k] is None or self.held[k] != now)
        self.order.remove(k)
        self.order.append(k)
        if self.held[k] != p:
            self.held[k] = p
            home.setProperty('d.f%d' % k, self.known[p])
            home.setProperty('d.l%d' % k, p)

    def take(self, new, now):
        while new:
            p, form = new.pop(0)
            self.known[p] = form
            self.put(p, now)


class Slots:
    """A file that is written again under its name may still be shown as it was, so the place nobody has stood in for the longest time comes next.
    What stands where is kept on the window: this script starts anew whenever the home comes back, and the places are as it left them."""
    def __init__(self, about):
        self.about = about
        if home.getProperty('d.root') != ROOT:          # another viewer of this device has places of their own
            for k in range(SLOTS):
                home.clearProperty('d.p%d' % k)
            home.setProperty('d.root', ROOT)

    def put(self, p):
        """The place the one of this picture stands in, or None when nobody does."""
        s = stem(p); r = self.about.get(s)
        if not r or r[2] != '1':
            return None
        held = [home.getProperty('d.p%d' % k) for k in range(SLOTS)]
        order = [int(k) for k in home.getProperty('d.at').split()]
        if sorted(order) != list(range(SLOTS)):
            order = list(range(SLOTS))
        if p in held:
            k = held.index(p)
        else:
            own, at, k = s.startswith('o_'), where(s), order[0]
            if not at:
                return None
            home.clearProperty('d.p%d' % k)
            if held[k] and stem(held[k]) in TUBES:
                home.clearProperty('d.' + stem(held[k]))
            try:
                for a in ('', 's'):
                    shutil.copyfile(os.path.join(at, s + a + '.png'), os.path.join(ROOT, 's%d%s.png' % (k, a)))
            except OSError:
                return None
            home.setProperty('d.q%d' % k, p.replace('/o_', '/f_') if own else p)
            home.setProperty('d.p%d' % k, p)
        order.remove(k)
        home.setProperty('d.at', ' '.join(str(j) for j in order + [k]))
        return k


class Fine:
    """Whoever stands in front, in the full width of a television. A film comes 1280 wide, and quickly; the big window shows it half as wide again. Once the eye has rested on it
    for a second the same picture is asked for in 1920. Until Kodi has it, the first one stays (<fadetime> in the drawing); if it never comes, nothing changes.
    Not on a device that has enough to do already, and not where the window is small."""
    SIZE = re.compile(r'^(https?://image\.tmdb\.org/t/p/)w(?:780|1280)/')

    def __init__(self):
        self.p = None
        for k in range(SLOTS):          # as another run of this script has left them
            if '/w1920/' in home.getProperty('d.q%d' % k):
                home.setProperty('d.q%d' % k, home.getProperty('d.p%d' % k))
        home.clearProperty('d.fo')

    def rest(self, p, whole):
        """The eye still rests on this one. whole: nobody steps out of it, so the picture itself is meant."""
        if p == self.p:
            return
        if home.getProperty('studio.eco') or not xbmc.getCondVisibility('!Skin.HasSetting(Onyx2LowMotion) + ![Window.IsActive(videos) | Control.IsVisible(870092) + !System.HasActiveModalDialog]'):
            return
        fine, n = self.SIZE.subn(r'\1w1920/', p)
        if whole:
            home.setProperty('d.f', fine if n else '')
            home.setProperty('d.fo', p if n else '')
        else:
            k = home.getProperty('d.k')
            if not k or home.getProperty('d.p' + k) != p:       # not on its feet yet
                return
            if n:
                home.setProperty('d.q' + k, fine)
        self.p = p

    def leave(self, p):
        """Another one has come. Whoever goes back to the last one sees it at once: the first picture is still at hand, the finer one would have to be fetched."""
        if self.p and self.p != p:
            for k in range(SLOTS):
                if home.getProperty('d.p%d' % k) == self.p and '/w1920/' in home.getProperty('d.q%d' % k):
                    home.setProperty('d.q%d' % k, self.p)
            home.clearProperty('d.fo')
            self.p = None


class Deck:
    """The cards round the window, where somebody rises above the edge as well.  A list says which of its pictures have one, so nobody ever stands on another film's card."""
    def __init__(self, later, about):
        self.later, self.about = later, about
        self.rows, self.said, self.size, self.next = {}, {}, {}, 0

    def read(self, row, at):
        x = ['Container(%d).ListItem%s.' % (row, '(%d)' % n if n else '') for n in at]
        out = [y.partition(' ')[::2] for y in get('\n'.join('$INFO[%sDBType]$INFO[%sUniqueID(tmdb)] $INFO[%sArt(fanart)]' % (y, y, y) for y in x)).split('\n')]
        return [(k, p) for k, p in out if p and k[-1:].isdigit()]

    def look(self, row, at, make=False):
        """What the cards of a list show; make: the small ones that are missing."""
        new = self.read(row, at)
        have = dict(self.rows.get(row, ()))
        for k, p in new:
            have.pop(k, None)
            have[k] = p
        self.rows[row] = list(have.items())[-40:]
        for k, p in new if make else ():
            self.need(k, p)
        return new

    def need(self, k, p):
        s = stem(p)
        r = self.about.get(s)
        if r and r[2] == '1' and self.later.cards.get(k, '').rstrip('-') != s:
            at = where(s)
            if at:
                self.later.card(k, p, os.path.join(at, s + '.png'))
            else:
                self.later.want(p, r[0], False, r)

    def say(self, but=()):
        """Told while nobody looks at these cards, or while they move."""
        for n, row in list(enumerate(ROWS.get(home.getProperty('povil.tab'), ()))) + [(5201, 5201)]:
            if row not in but and row in self.rows:
                self.put('d.c%d' % n, '\n'.join(p for k, p in self.rows[row] if self.later.cards.get(k) == stem(p)))

    def put(self, k, t):
        if t != self.said.get(k, ''):
            self.said[k] = t
            home.setProperty(k, t)

    def rest(self, first):
        """The eye rests (first: since a moment ago). What it may reach next is made ready."""
        now = get('System.CurrentControlID')
        now = int(now) if now.isdigit() else 0
        if now == 5201:                         # more like this one, on a film's own page
            if first:
                self.look(now, range(-3, 5), True)
            return self.say((5201,))
        if not xbmc.getCondVisibility('Window.IsActive(home)'):
            return
        rows = ROWS.get(home.getProperty('povil.tab'), ())
        if not rows:
            return
        if time.monotonic() > self.next:        # lists that have come, or changed
            self.next = time.monotonic() + 2
            size = get('|'.join('$INFO[Container(%d).NumItems]' % r for r in rows)).split('|')
            for r, n in zip(rows, size):
                if n not in ('', '0') and self.size.get(r) != n:
                    self.size[r] = n
                    self.look(r, range(min(24, int(n))))
                    first = True
        full = [r for r in rows if self.size.get(r)]
        if first and full:
            i = full.index(now) if now in full else 0
            here = self.look(full[i], range(-3, 6), True)
            for r in full[i + 1:i + 2]:
                self.look(r, range(-3, 4), True)
            if rows[0] in (5011, 5021, 5051) and full[i] == rows[0] and len(here) > 3 and not home.getProperty('studio.eco'):
                k, p = self.read(rows[0], (0,))[0] if self.read(rows[0], (0,)) else ('', '')
                if k:
                    self.need('w' + k, p)
                    self.tile = (rows[0], k, p)
        if getattr(self, 'tile', None) and not home.getProperty('inf.all'):
            r, k, p = self.tile
            self.put('d.w%d' % r, p if self.later.cards.get('w' + k) == stem(p) else '')
        self.say(() if not xbmc.getCondVisibility('Control.IsVisible(870092)') else full)


def quiet():
    """Nobody has touched the remote for a while, and nothing else is on the screen."""
    if xbmc.getGlobalIdleTime() < int(home.getProperty('inf.restafter') or 90) or home.getProperty('inf.rest') or not home.getProperty('inf.seen'):
        return False
    return xbmc.getCondVisibility('Window.IsActive(home) + !System.HasActiveModalDialog + !Player.HasMedia + !System.ScreenSaverActive')


def guide(number):
    """One of the viewer's own channels: what is on and what comes after it, out of Kodi's own guide"""
    ask = {'jsonrpc': '2.0', 'id': 1, 'method': 'PVR.GetChannelDetails', 'params': {'channelid': number, 'properties': ['broadcastnow', 'broadcastnext']}}
    try:
        return guided(json.loads(xbmc.executeJSONRPC(json.dumps(ask)))['result']['channeldetails'])
    except (KeyError, TypeError, ValueError):           # there is no live TV any more
        return []


DOORS = {'9590': ('movie', 1), '9591': ('tvshow', 1), '8400': ('movie', 0), '8401': ('tvshow', 0)}         # the buttons that open a flight (dive62.py): films or series, the short one or the long one


def helper(got, about, log):
    """What draws the films of a flight takes a moment to load, and nobody waits for it: it is fetched beside the loop, once."""
    try:
        from dive62 import Ahead
        got.append(Ahead(about, log))
    except Exception as e:
        log('ahead: ' + type(e).__name__)


def main():
    me = '%.6f' % time.time()
    home.setProperty('d.run', me)
    home.setProperty('d.ver', get('$INFO[System.AddonVersion(skin.povil.onyx)]'))
    home.setProperty('d.who', get('System.ProfileName'))
    try:
        loop(me)
    finally:
        if home.getProperty('d.run') == me:
            home.clearProperty('d.run')


def loop(me):
    mon = Mon()
    try:
        os.makedirs(ROOT, exist_ok=True)
    except OSError:                 # a device that is full: nobody steps out, but the light and the words are there
        pass
    about = known()
    slots = Slots(about)
    slow = int(home.getProperty('inf.slow') or 1)
    n, last, shown, since, rested = 0, None, None, 0, time.monotonic()
    door, turned = home.getProperty('inf.seen'), 0
    name = meta = ep = None
    asked = dark = beside = False
    seen, away, looked, rest, wished = None, 0, 0, None, {}
    stood, ahead, helped, born = 0, [], False, time.monotonic()
    press = '', None, 0
    under, p, odd, old = True, None, [], False
    plain = xbmc.getCondVisibility('Skin.HasSetting(StudioNoTint)')         # the viewer asked for gold instead of the colours of the films
    later = Later(ROOT, SERVER, lambda t: xbmc.log('[Onyx] ' + t, xbmc.LOGINFO), SHELF, CARDS)      # for films nobody has prepared yet
    deck = Deck(later, about)
    fine = Fine()
    posters = Posters()
    tuned = Tuned(CARDS, OWN, picture, lambda t: xbmc.log('[Onyx] ' + t, xbmc.LOGINFO))
    air = Air(home.setProperty, tuned, cut, bool(home.getProperty('studio.eco')) or xbmc.getCondVisibility('Skin.HasSetting(Onyx2LowMotion)'), guide)
    if door:
        home.setProperty('inf.out', '1')
    home.setProperty('d.on', '1')
    while not mon.abortRequested() and not mon.end and home.getProperty('d.run') == me and not home.getProperty('five.quit'):
        n += 1
        home.setProperty('d.t', str(n))
        try:
            press = arrived(home.getProperty('d.wait'), press)
            ask = home.getProperty('d.ask')
            if ask:
                home.clearProperty('d.ask')
                for a in ask.split('\n')[:8]:
                    r = about.get(stem(a))
                    if slots.put(a) is None and r and r[2] == '1':          # known, but its outline is not on the device yet
                        wished[a] = 1
                        later.want(a, r[0], False, r)
            p, about_it, called, line, channel, box, said = (get(SAID).split('\u00a6', 6) + [''] * 7)[:7]         # (all of one moment; and a text box, never a label: see scene.now)
            if p and under:                 # at first, and whenever something that lay on top is gone (the menu may have been changed there)
                for k, v in told(menu(get, xbmc.getCondVisibility)).items():
                    home.setProperty(k, v)
            under, p = not p, p or last     # a small dialog on top has no such label: the scene behind it stays as it is
            now = time.monotonic()
            if not under:                   # a channel, and a name an add-on wrote in colours, are told in other words
                high, bar, raw = called.partition('|')
                raw = air.hear(channel, raw, now)
                called = '%s|%s' % (air.high or high, raw) if bar else ''
            kind = air.step(now)
            for q in icons() if kind else ():
                tuned.tune(kind, q, False)
            if home.getProperty('inf.seen') != door:        # the door opens: a moment later, when one can see through it, somebody comes out
                door, turned = home.getProperty('inf.seen'), now
                home.clearProperty('inf.out')
            elif door and turned and now - turned > 1.15 * slow:
                turned = 0
                home.setProperty('inf.out', '1')
            if called not in (name, ''):
                name = called
                home.setProperty('d.n', large(name))
            away = 0 if box else away + 1
            if said or seen and away == 12:         # a search for sources is on the screen (empty for a moment whenever the add-on writes), or it is over
                c = counted(said) if said else None
                if c != seen:
                    seen = c
                    for k in range(3):
                        home.setProperty('d.s%d' % k, str(c[0][k]) if c else '')
                    home.setProperty('d.s', str(c[1]) if c else '')
                    home.setProperty('d.sl', c[2] if c else '')
            if p != last or about_it not in (meta, ''):
                meta = about_it
                home.setProperty('d.meta', fits(*room(meta, about.get(stem(p)))))
            if p != last or line != ep and (line or not under):         # (back on the buttons there may be nothing to say)
                ep = line
                home.setProperty('d.ep', episode(*room(ep, about.get(stem(p)))))
                home.setProperty('five.en', '' if ep[:1] == '*' else re.sub(r'^(?:פרק|Episode)\s*\d+$', '', episode(ep, 1180).partition('  \u00b7  ')[2]))          # (the name alone: Onyx 5 writes season and number in gold before it, and many have no other name than their number)
            if p != last:                   # at once: on which side there is room, and the colour of the light
                last, since = p, now
                r = about.get(stem(p))
                old = False
                if old and not r and p not in later.lights:         # nobody has cut it yet: a short look, so that the words begin on the quieter side and the light is its own
                    later.look(p)
                    for _ in range(10):
                        if p in later.lights or mon.waitForAbort(.01):
                            break
                first = later.lights.get(p) if not r and old else None
                posters.take(later.tall, p)
                if p in posters.known:
                    posters.put(p)
                home.setProperty('d.side', r[0] if r else first[1] if first and p not in posters.known else 'R')
                home.setProperty('d.w', r[1] if r else '0')
                home.setProperty('d.col', GOLD if plain else 'FF' + r[3:9] if r else 'FF' + first[0] if first else GOLD)
                here = r and (r[2] != '1' or later.fine or where(stem(p)))         # without its outline a film is shown whole
                home.setProperty('d.m', r[9:10] or '0' if here else '0')
                home.setProperty('d.cu', r[10:11].strip('-') if here else '')
                home.setProperty('d.for', p)
                asked, beside, dark = not old, not old, old and not r and p not in later.lights
                if old:
                    deck.say()
                else:
                    shown = p
            elif dark and p in later.lights:            # its own light comes on
                dark = False
                if later.lights[p] and stem(p) not in about and not plain:
                    home.setProperty('d.col', 'FF' + later.lights[p][0])
            elif p and not asked and now - since > .7 * slow and stem(p) not in about:      # somebody has come to a film which nobody has prepared
                asked = True
                later.want(p, home.getProperty('d.side'), True)
            elif p and p != shown and now - since > .16 * slow:      # the eye has stopped here: somebody may step out
                shown = p
                k = slots.put(p)
                if k is not None:
                    steps_out(k, p)
                elif (about.get(stem(p)) or '000')[2] == '1':       # known, but its outline is not here yet
                    later.want(p, home.getProperty('d.side'), True, about[stem(p)])
            elif p and not beside and now - since > .3 * slow:
                beside = True
                fine.leave(p)
                for q in near():
                    r = about.get(stem(q))
                    if r and r[2] == '1' and not where(stem(q)):
                        later.want(q, r[0], False, r)
                    elif not r and q not in later.lights:
                        later.look(q, False)
                    elif q in posters.known:
                        posters.put(q, p)
            if old and p and not under and now - since > .95 * slow and p == shown:
                fine.rest(p, (about.get(stem(p)) or '000')[2] != '1')
            if old and p and now - since > .8 * slow and now - looked > .4:
                looked = now
                deck.rest(rest != p)
                rest = p
            if p and not under and now - since > .3 * slow and now - stood > .25:           # on a button that opens a flight: its films are drawn while the eye still rests there
                stood, on = now, get('System.CurrentControlID')
                if not helped and (on in DOORS or now - born > 8 and not home.getProperty('studio.eco')):
                    helped = True
                    threading.Thread(target=helper, args=(ahead, about, later.log), name='OnyxHelper', daemon=True).start()
                if ahead:
                    ahead[0].look(on, p)
            if old and later.old:       # outlines of 4.0.0 to be drawn again: not before the home has settled, and never while something plays
                later.calm = now - born > 20 and not under and not xbmc.getCondVisibility('Player.HasMedia')
                if later.calm and not later.thread:
                    later.go()
            posters.take(later.tall, p)
            new = later.take()
            while new:
                about[stem(new[0])] = r = new[1]
                if new[0] == p and r[0] == home.getProperty('d.side') and r[2] == '1':     # it is still on the screen, and its words can stay where they are: out
                    home.setProperty('d.w', r[1])
                    home.setProperty('d.m', r[9:10])
                    home.setProperty('d.cu', r[10:11].strip('-'))
                    k = slots.put(p)
                    if k is not None:
                        steps_out(k, p)
                elif wished.pop(new[0], None):          # another window waits for this one
                    slots.put(new[0])
                new = later.take()
            if now - rested > 1 and now - since > 5 and quiet():
                rested = now + 60           # not again within a minute, whatever comes of it
                xbmc.executebuiltin('RunScript(special://skin/scripts/inf62.py,rest)')
        except Exception as e:          # one odd film must not take the light and the characters away from all the others
            if repr(e) not in odd and len(odd) < 8:
                odd.append(repr(e))
                xbmc.log('[Onyx] %s: %s' % (stem(p or '')[:6], repr(e)[:160]), xbmc.LOGWARNING)
            if p and home.getProperty('d.for') != p:            # this one is shown whole, in the light of the skin
                for k, v in (('side', 'R'), ('w', '0'), ('col', GOLD), ('m', '0'), ('cu', ''), ('for', p)):
                    home.setProperty('d.' + k, v)
            last, since = p, time.monotonic()
        mon.waitForAbort(.05 if time.monotonic() - max(since, air.since) < 3 else .1)
    later.stop()
    tuned.stop()
    if ahead:
        ahead[0].stop()


if __name__ == '__main__':
    main()
