# -*- coding: utf-8 -*-
"""Films whose outline is not on this device yet.  Nothing runs every day for them:
    the shelf       thousands of films were cut once and lie there ready, each with its line; an outline is fetched when somebody stands on the film.
                    The skin knows the lines of those that were there when it was made, and asks for the others as well: the shelf grows between its versions
    the service     a film nobody has met before is cut the first time anybody stands on it, once, for everybody, and is kept
    want(picture, side, now, line)    a film the screen is on (now) or one that is near it; side: where its words are read at this moment; line: what the skin knows of it
    take()                      (picture, line) of one that has just become ready, or None
    card(name, picture, outline)    the small one that rises above the edge of the film's card; cards[name] says from which picture it was made
    look(picture, now)          the first look at one nobody has cut: a moment later lights[picture] is its colour and the quieter side, and in tall it stands when it is a poster
Everything slow happens in a thread of its own. When the service does not answer, or has done all it may do this month, films simply stay in their window."""
import io, json, os, re, threading, time
from urllib.parse import quote, unquote
import xbmcvfs           # (what is needed for the network only is loaded when something is fetched: a window that opens has no time for it)
LINE = re.compile(r'^[LR][012][01][0-9A-F]{6}[0-9a-f][LR-]$')
TMDB = re.compile(r'^https?://image\.tmdb\.org/t/p/\w+/([A-Za-z0-9]{20,40})\.jpg$')       # nothing but pictures of TMDb is ever asked for
MOST, DAY = 15, 86400          # films one device may ask the service for in a day
WAIT, LARGEST = 20, 400000     # an answer: at most this many seconds, however slowly it drips in, and this many bytes
REACH, QUIET = 4, 8            # seconds until a server is reached, and between one piece of its answer and the next
KEEP = 800                     # outlines that stay on the device, some 16 MB (all the rows of the home hold about 700 films); the ones that came first go first
REST = 2                       # seconds between two outlines that are drawn again: a small box works a third of a second on each
CARDS, FULLS = 500, 40          # small ones that stay: for cards some 8 KB each, for the wall of places some 100 KB
MAGIC, SHARP = b'ONX1', b'ONX2'                # a film on the shelf: this, its line (12 letters), how long the outline is (4 bytes), the outline, its shadow


def opener(met):
    """A server is reached quickly or given up, and met(connection) is told the moment it stands: Kodi waits for every thread when
    it closes, and one that listens to a server that says nothing can only be woken by ending its connection."""
    from urllib.request import HTTPHandler, HTTPSHandler, build_opener

    class Told:
        def do_open(self, make, request, **more):
            def one(host, **a):
                c = make(host, **a)
                go = c.connect

                def connect():
                    c.timeout = REACH
                    go()
                    c.sock.settimeout(QUIET)
                    met(c.sock)
                c.connect = connect
                return c
            return super().do_open(one, request, **more)
    return build_opener(type('Plain', (Told, HTTPHandler), {}), type('Safe', (Told, HTTPSHandler), {}))


def name(p):
    m = TMDB.match(unquote(p[8:]).rstrip('/') if p.startswith('image://') else p)
    return m.group(1) if m else ''


def picture(p):
    """The film's picture as Kodi has already loaded it for the screen."""
    f = xbmcvfs.File(p if p.startswith('image://') else 'image://%s/' % quote(p, safe=''))
    try:
        return bytes(f.readBytes())
    finally:
        f.close()


def opened(raw):
    """An answer is only believed when it is a small picture."""
    from PIL import Image
    im = Image.open(io.BytesIO(raw))
    if im.format not in ('PNG', 'JPEG', 'WEBP') or not (320 <= im.width <= 2000 and 180 <= im.height <= 1200):
        raise ValueError('not an outline')
    im.load()
    return im


def packed(line, mask, soft, sharp=False):
    """sharp: the outline has the edge crisp in cut62.py gives it (a second time it would eat into the figure). What the shelf holds today has not."""
    return (SHARP if sharp else MAGIC) + line.encode().ljust(12) + len(mask).to_bytes(4, 'big') + mask + soft


def whole_png(b):
    """From its first bytes to its last, and no larger than a screen: a few bytes can open into a picture that fills the memory of a small box."""
    size = [int.from_bytes(b[k:k + 4], 'big') for k in (16, 20)]
    return b[:8] == b'\x89PNG\r\n\x1a\n' and b[12:16] == b'IHDR' and b[-8:-4] == b'IEND' and 0 < size[0] <= 2000 and 0 < size[1] <= 1200


def unpacked(raw):
    n = int.from_bytes(raw[16:20], 'big')
    line, mask, soft = raw[4:16].decode('ascii').strip(), raw[20:20 + n], raw[20 + n:]
    if raw[:4] not in (MAGIC, SHARP) or not LINE.match(line) or not whole_png(mask) or not whole_png(soft):
        raise ValueError('not from the shelf')
    return line, mask, soft


def sharper(mask):
    """An outline that was made before, with the edge it gets today (crisp in cut62.py). One that cannot be drawn again stays as it is."""
    try:
        from PIL import Image
        import cut62
        im = opened(mask)
        return png(Image.merge('LA', (im.getchannel('L'), cut62.crisp(im.getchannel('A')))))
    except Exception:
        return mask


def form(p, w, h):
    """A picture that is not blown up to the width of the window: t = a poster, u = one of an unusual shape, s = a square, w = a wide one with the programme's name drawn in it."""
    if w < 1.25 * h:
        return 't' if .6 < w / h < .8 else 'u' if w < .86 * h else 's'
    return 'w' if 'kaltura.com/' in p and '/width/1920/' in p else ''           # (the pictures of episodes come from there in another size)


class Later:
    def __init__(self, root, server, log=lambda t: None, shelf='', small=''):
        self.root, self.server, self.log, self.shelf = root, server.rstrip('/'), log, shelf.rstrip('/')
        self.more, self.todo, self.done, self.bad = {}, [], [], {}
        self.lock, self.wake, self.end, self.thread, self.closed = threading.Lock(), threading.Event(), False, None, 0
        self.day, self.asked = 0, 0
        self.line = self.opener = None
        self.eyes, self.ahead, self.lights, self.tall = [], [], {}, []
        self.small, self.cards, self.make = small, {}, []
        self.old, self.calm = self.soft(), False       # calm: the home stands still and nothing plays (deep62.py says so)
        self.fine = bool(shelf)         # whether an outline can be expected in a moment
        for f, d in ((os.path.join(root, 'more.json'), self.more), (os.path.join(small, 'cards.json'), self.cards)):
            try:
                with open(f, encoding='utf8') as f:
                    d.update({k: v for k, v in json.load(f).items() if isinstance(v, str) and (d is self.cards or LINE.match(v))})
            except (OSError, ValueError, AttributeError):       # not there yet, cut off, or something else
                pass

    def soft(self):
        """The outlines Onyx 4.0.0 has left here, with the edge they had then. Each is drawn again once, when there is nothing else to do; what is still to be done is written down."""
        try:
            with open(os.path.join(self.root, 'soft.json'), encoding='utf8') as f:
                return [s for s in json.load(f) if isinstance(s, str)]
        except (OSError, ValueError, TypeError):
            try:
                there = {f[:-4] for f in os.listdir(self.root) if f.endswith('.png')}
            except OSError:
                there = set()
            return self.left(sorted(s for s in there if s + 's' in there and len(s) >= 20))

    def left(self, old):
        try:
            whole(os.path.join(self.root, 'soft.json'), json.dumps(old, separators=(',', ':')).encode())
        except OSError:                 # (nowhere to write: then nothing is drawn again either)
            return []
        return old

    def again(self):
        s, f = self.old[0], os.path.join(self.root, self.old[0] + '.png')
        self.old = self.left(self.old[1:])          # written down first: one that was cut off in the middle is not done twice
        if s in self.more and os.path.exists(f):
            at = os.stat(f)
            with open(f, 'rb') as x:
                was = x.read()
            whole(f, sharper(was), True)
            os.utime(f, (at.st_atime, at.st_mtime))     # it is as old as it was (fewer)

    def want(self, p, side='', now=False, line=''):
        s = name(p)
        if not s or time.time() < self.bad.get(s, 0) or not (self.shelf or self.server and time.time() >= self.closed):
            return
        if s in self.more and (self.more[s][2] != '1' or os.path.exists(os.path.join(self.root, s + '.png'))):
            return
        with self.lock:
            if now:                         # the one the viewer is looking at goes first, and its words stay where they are
                self.todo = [x for x in self.todo if x[0] != s] + [(s, p, side, line)]
            elif all(x[0] != s for x in self.todo):
                self.todo.insert(0, (s, p, side, line))
            self.todo = self.todo[-24:]
        self.go()

    def go(self):
        if not self.thread:
            self.thread = threading.Thread(target=self.run, daemon=True)
            self.thread.start()
        self.wake.set()

    def card(self, key, p, outline):
        if self.small and name(p) and time.time() > self.bad.get(key, 0) and all(x[0] != key for x in self.make):
            self.make = self.make[-40:] + [(key, p, outline)]
            self.go()

    def look(self, p, now=True):
        if p.startswith('image://') or p.startswith('http'):        # (what the skin brings along has its own line)
            if len(self.lights) > 600:
                self.lights.clear()
            if p not in self.eyes and p not in self.ahead:
                (self.eyes if now else self.ahead).append(p)
                if len(self.eyes) + len(self.ahead) == 1:
                    threading.Thread(target=self.see, daemon=True).start()
            elif now and p not in self.eyes:
                self.eyes.append(p)

    def see(self):
        while (self.eyes or self.ahead) and not self.end:
            p = self.eyes[-1] if self.eyes else self.ahead[0]       # of all the ones that were on the screen only the last matters; then those beside it
            if p not in self.lights:
                try:
                    from PIL import Image
                    import cut62
                    im = Image.open(io.BytesIO(picture(p)))
                    w, h = im.size
                    how = form(p, w, h)
                    if how:
                        self.tall.append((p, how))
                    self.lights[p] = cut62.light(im)
                except Exception as e:
                    self.lights[p] = None
                    self.log('%s light %s' % (name(p)[:6], type(e).__name__))
            if p in self.eyes:
                del self.eyes[:self.eyes.index(p) + 1]
            if p in self.ahead:
                self.ahead.remove(p)

    def take(self):
        with self.lock:
            return self.done.pop(0) if self.done else None

    def stop(self):
        self.end = True
        self.wake.set()
        self.cut()

    def met(self, line):
        self.line = line
        if self.end:                # Kodi was closed while the server was being reached
            self.cut()

    def cut(self):
        """Whoever listens to it wakes up at once. (On Windows only closing it does that.)"""
        line = self.line
        try:
            if line:
                import _socket
                import socket
                socket.socket.shutdown(line, socket.SHUT_RDWR)
                if os.name == 'nt':
                    _socket.socket.close(line)
        except OSError:             # it has ended by itself
            pass

    def run(self):
        while not self.end:
            with self.lock:
                x = self.todo.pop() if self.todo else None
            if x is None:
                t = time.time()
                if self.make:                   # nothing is waited for: one more small one for a card, and as long a rest afterwards
                    y = self.make.pop(0)
                    try:
                        self.little(*y)
                    except Exception as e:
                        self.bad[y[0]] = time.time() + 600
                        self.log('card %s %s' % (y[0], type(e).__name__))
                elif self.old and self.calm:
                    try:
                        self.again()
                    except OSError as e:
                        self.log('again %s' % type(e).__name__)
                self.wake.wait(min(2, 1.5 * (time.time() - t)) if self.make else max(REST, 6 * (time.time() - t)) if self.old else 5)
                self.wake.clear()
                continue
            try:
                self.one(*x)
                self.fine = bool(self.shelf)
            except Exception as e:
                code = getattr(e, 'code', None)
                self.bad[x[0]] = time.time() + (7 * DAY if code == 404 else 600)
                if code:                    # the server has answered. 404: nothing to cut for this one; 429: enough for today; 503: enough for this month
                    if code in (429, 503):
                        self.closed = time.time() + 6 * 3600
                else:                       # no network, a broken picture, no Pillow: the film stays in its window, and is tried again later
                    self.fine = False
                    self.log('%s %s' % (x[0][:6], type(e).__name__))

    def little(self, key, p, outline):
        from PIL import Image
        import cut62
        im = cut62.card(Image.open(io.BytesIO(picture(p))), Image.open(outline), key[:1] == 'w')
        if self.end:
            return
        os.makedirs(self.small, exist_ok=True)
        if im:
            whole(os.path.join(self.small, key + '.png'), png(im))
        cards = dict(self.cards)
        cards.pop(key, None)
        cards[key] = name(p) + ('' if im else '-')
        for w, most in ((False, CARDS), (True, FULLS)):
            for k in [k for k in cards if (k[:1] == 'w') == w][:-most]:
                del cards[k]
                try:
                    os.remove(os.path.join(self.small, k + '.png'))
                except OSError:
                    pass
        whole(os.path.join(self.small, 'cards.json'), json.dumps(cards, separators=(',', ':')).encode())
        self.cards = cards

    def count(self):
        """How many films this device has asked for today, in all the runs of the day together."""
        day = int(time.time() // DAY)
        if day != self.day:
            self.day, self.asked = day, 0
            try:
                with open(os.path.join(self.root, 'asked.json'), encoding='utf8') as f:
                    then, n = json.load(f)
                if then == day:
                    self.asked = int(n)
            except (OSError, ValueError, TypeError):
                pass
        return self.asked

    def load(self, url):
        from urllib.request import Request
        until, got = time.monotonic() + WAIT, b''
        try:
            self.opener = self.opener or opener(self.met)       # (here, not at the start: it reads the certificates of the device)
            with self.opener.open(Request(url, headers={'User-Agent': 'Onyx'}), timeout=QUIET) as r:
                while True:
                    more = r.read1(32768)       # what has come in by now
                    got += more
                    if self.end or time.monotonic() > until or len(got) > LARGEST:
                        raise ValueError('ended' if self.end else 'too much' if len(got) > LARGEST else 'too slow')
                    if not more:
                        return got
        finally:
            self.line = None

    def one(self, s, p, side, line=''):
        t = time.time()
        if self.shelf:                  # plain files, free however often they are asked for; the service only cuts what is not there
            try:
                raw = self.load('%s/%s.onx' % (self.shelf, s))
                line, mask, soft = unpacked(raw)
                mask = mask if raw[:4] == SHARP else sharper(mask)
            except OSError as e:
                if getattr(e, 'code', 0) != 404:
                    raise
            else:
                return self.end or self.keep(s, p, line, mask, soft, 'from the shelf in %.2fs' % (time.time() - t))
        if not self.server or time.time() < self.closed:
            self.bad[s] = time.time() + 3600
            return
        if self.count() >= MOST:
            self.closed = time.time() + 3600
            return
        self.asked += 1
        whole(os.path.join(self.root, 'asked.json'), json.dumps([self.day, self.asked]).encode())
        raw = opened(self.load('%s/%s.png' % (self.server, s)))
        if self.end:
            return
        import cut62
        mid = time.time()
        line, mask, soft, why = cut62.ready(raw, opened(picture(p)), side)
        self.keep(s, p, line, png(mask), png(soft), '%s asked %.1fs, finished in %.2fs' % (why, mid - t, time.time() - mid))

    def keep(self, s, p, line, mask, soft, how):
        for a, b in (('s', soft), ('', mask)):          # (the shadow first: when the outline is there, everything is)
            if b:
                whole(os.path.join(self.root, s + a + '.png'), b)
        self.more[s] = line
        if s in self.old:               # it had gone, and has come again as it is made today
            self.old = self.left([x for x in self.old if x != s])
        self.fewer()
        whole(os.path.join(self.root, 'more.json'), json.dumps(self.more, separators=(',', ':')).encode())
        self.log('%s %s %s' % (s[:6], line, how))
        with self.lock:
            self.done.append((p, line))

    def fewer(self):
        """The device does not fill up: what came first goes first."""
        there = {f[:-4] for f in os.listdir(self.root) if f.endswith('.png')}
        have = [s for s in there if s + 's' in there and len(s) >= 20]
        if len(have) > KEEP:
            age = {s: os.path.getmtime(os.path.join(self.root, s + '.png')) for s in have}
            for s in sorted(have, key=age.get)[:len(have) - KEEP]:
                for a in ('', 's'):
                    try:
                        os.remove(os.path.join(self.root, s + a + '.png'))
                    except OSError:
                        pass
                self.more.pop(s, None)
        for s in list(self.more)[:max(0, len(self.more) - 4 * KEEP)]:           # (a line without an outline: nobody steps out of that one)
            self.more.pop(s)


def png(im):
    b = io.BytesIO()
    if im:
        im.save(b, 'PNG')
    return b.getvalue()


def whole(f, b, down=False):
    """All of it or nothing: whoever reads meanwhile sees the file as it was. down: it is on the disk before it takes the place of a good one, whatever happens to the power."""
    with open(f + '.new', 'wb') as o:
        o.write(b)
        if down:
            o.flush()
            os.fsync(o.fileno())
    os.replace(f + '.new', f)
