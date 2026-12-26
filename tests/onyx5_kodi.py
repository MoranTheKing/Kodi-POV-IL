"""A small Kodi for the tests of Onyx 5's scripts: a clock that jumps, one thread at a time, a player, windows, the skin's settings.

What was read in Kodi itself (21.3 and 22) and is kept here, because the scripts have to live with it:
* ``Dialog.Close(all,true)`` takes a script's window off the screen, but its ``doModal()`` goes on waiting (POV and Umbrella do that after every start of a film);
* a built-in is done by the main thread a frame later, unless the script waits for it;
* the amplification of a film or channel is remembered for that file."""
import heapq
import importlib.util
import itertools
import json
import pathlib
import queue
import re
import sys
import threading
import time as real
import types

SKIN = pathlib.Path(__file__).resolve().parents[1] / 'skin.povil.onyx'
FRAME = .03


class Over(BaseException):
    """The test is over: whoever still waits goes home."""


class Clock:
    """Whoever sleeps is put in a row; the clock jumps to the first of them. Only one runs at any moment, so every run is the same."""

    def __init__(self, at):
        self.now, self.row, self.seq, self.over, self.here = at, [], itertools.count(), False, threading.local()
        self.here.bell = threading.Event()

    def sleep(self, s):
        me = self.here.bell
        heapq.heappush(self.row, (self.now + max(0., s), next(self.seq), me))
        self.next(me)
        if self.over:
            raise Over()

    def next(self, me=None):
        if not self.row:
            return
        at, _, bell = heapq.heappop(self.row)
        self.now = max(self.now, at)
        if bell is me:
            return
        bell.set()
        if me:
            me.wait()
            me.clear()

    def start(self, f, *a):
        bell, ended = threading.Event(), []

        def run():
            self.here.bell = bell
            bell.wait()
            bell.clear()
            try:
                if not self.over:
                    f(*a)
            except (Over, SystemExit):
                pass
            except BaseException as e:          # noqa: B036 (a script that falls has to be seen by the test)
                self.fell.append(e)
            ended.append(1)
            if not self.over:
                self.next()
        heapq.heappush(self.row, (self.now, next(self.seq), bell))
        t = threading.Thread(target=run, daemon=True)
        t.start()
        return ended
    fell = ()


class Kodi:
    def __init__(self, folder, at=(2026, 12, 26, 19, 0)):
        self.folder = pathlib.Path(folder)
        self.clock = Clock(real.mktime(tuple(at) + (0, 0, 0, -1)))
        self.clock.fell = []
        self.props, self.strings, self.bools, self.true = {}, {}, set(), set()
        self.film, self.windows, self.volume, self.amp, self.said, self.asked, self.answers = None, [], 100, {}, [], [], []
        self.slider, self.did, self.passes, self.pages, self.modules = None, [], True, {}, {}
        self.q = queue.Queue()
        self.clock.start(self.main)

    # -- time, threads
    def run(self, s):
        self.clock.sleep(s)
        if self.clock.fell:
            raise self.clock.fell[0]

    def until(self, f, s=60.):
        end = self.clock.now + s
        while not f():
            if self.clock.now > end:
                raise AssertionError('it did not come within %d seconds' % s)
            self.run(.1)

    def close(self):
        """The end of a test."""
        self.clock.over = True
        for _, _, bell in self.clock.row:
            bell.set()

    def main(self):
        while True:
            self.clock.sleep(FRAME)
            while not self.q.empty():
                f, done = self.q.get()
                f()
                done.append(1)
            p = self.film
            if p and not p['paused'] and self.at() >= p['total']:
                self.film = None

    # -- the player
    def at(self):
        p = self.film
        return p and p['from'] + (0 if p['paused'] else self.clock.now - p['since'])

    def play(self, file, total=1200., at=0., **tags):
        self.film = dict(tags, file=file, total=total, since=self.clock.now, paused=False, **{'from': at})

    def pause(self):
        p = self.film
        if p:
            p['from'], p['since'], p['paused'] = self.at(), self.clock.now, not p['paused']

    def stop(self):
        self.film = None

    def seek(self, t):
        if self.film:
            self.film['from'], self.film['since'] = float(t), self.clock.now

    # -- built-ins
    def builtin(self, c, wait=False):
        n, a = re.match(r'([\w.]+)(?:\((.*)\))?$', c, re.S).groups()
        a = (a or '').split(',')
        done = []

        def f():
            self.did.append(c)
            k = n.lower()
            if k == 'skin.setstring':
                self.strings[a[0]] = ','.join(a[1:])
            elif k == 'skin.reset':
                self.strings.pop(a[0], None)
                self.bools.discard(a[0])
            elif k == 'skin.setbool':
                self.bools.add(a[0])
            elif k == 'skin.togglesetting':
                self.bools ^= {a[0]}
            elif k == 'dialog.close':
                if a[0] == 'all':
                    for w in self.windows:
                        w.shown = False
                elif a[0] == 'sliderdialog':
                    self.slider = None
            elif k == 'playercontrol':
                {'Stop': self.stop, 'Play': self.pause}[a[0]]()
            elif k == 'action' and a[0].startswith('VolAmp') and self.film:
                key = self.film['file']
                self.amp[key] = self.slider = max(0, min(60, self.amp.get(key, 0) + (1 if a[0].endswith('Up') else -1)))
        self.q.put((f, done))
        while wait and not done:
            self.clock.sleep(FRAME)

    # -- conditions and labels (what is not known here raises: a test must not pass because a question was not understood)
    def vis(self, s):
        toks = [t.strip() for t in re.findall(r'\[|\]|\+|\||!|(?:[^\[\]+|!(]|\((?:[^()]|\([^()]*\))*\))+', s)]
        toks, i = [t for t in toks if t], [0]

        def either():
            v = both()
            while i[0] < len(toks) and toks[i[0]] == '|':
                i[0] += 1
                v = both() or v
            return v

        def both():
            v = one()
            while i[0] < len(toks) and toks[i[0]] == '+':
                i[0] += 1
                v = one() and v
            return v

        def one():
            t = toks[i[0]]
            i[0] += 1
            if t == '!':
                return not one()
            if t == '[':
                v = either()
                assert toks[i[0]] == ']', s
                i[0] += 1
                return v
            return self.atom(t)
        v = either()
        assert i[0] == len(toks), s
        return bool(v)

    def text(self, x):
        m = re.match(r'(?i)Window\(home\)\.Property\((.*)\)$', x.strip())
        return self.props.get(m[1], '') if m else self.label(x.strip())

    def atom(self, t):
        p, l = self.film, t.lower()
        if t in self.true:
            return True
        plain = {'player.hasvideo': p, 'player.hasmedia': p, 'player.playing': p and not p['paused'], 'player.paused': p and p['paused'], 'player.caching': 0, 'player.seeking': 0, 'true': 1,
                 'player.passthrough': p and p.get('through') and self.passes, 'pvr.isplayingtv': p and p.get('content') == 'livetv', 'system.hasactivemodaldialog': any(w.shown for w in self.windows),
                 'system.hasvisiblemodaldialog': any(w.shown for w in self.windows), 'window.isactive(busydialog)': 0}
        if l in plain:
            return bool(plain[l])
        m = re.match(r'([\w.]+)\((.*)\)$', t, re.S)
        k, a = m[1].lower(), m[2]
        if k == 'skin.hassetting':
            return a in self.bools
        if k == 'string.isempty':
            return self.text(a) == ''
        if k in ('string.isequal', 'string.startswith', 'string.contains'):
            x, y = a.rsplit(',', 1)
            x, y = self.text(x).lower(), y.strip().lower()
            return {'string.isequal': x == y, 'string.startswith': x.startswith(y), 'string.contains': y in x}[k]
        if k == 'videoplayer.content':
            return bool(p) and p.get('content') == a.lower()
        if k == 'window.isactive':
            return {'fullscreenvideo': p is not None, 'home': p is None, 'sliderdialog': self.slider is not None}.get(a.lower(), any(w.shown and w.xml.lower() == a.lower() for w in self.windows))
        if k == 'window.isvisible':
            return a.lower() == 'home' or any(w.shown and w.xml.lower() == a.lower() for w in self.windows)
        if k in ('system.hasaddon', 'system.addonisenabled'):
            return True
        if k == 'player.process':
            return bool(p and p.get('chip', True))
        if k in ('system.idletime', 'control.hasfocus', 'integer.isequal'):
            return False
        raise KeyError(t)

    def label(self, x):
        p = self.film or {}
        m = re.match(r'Skin\.String\((.*)\)$', x)
        if m:
            return self.strings.get(m[1], '')
        m = re.match(r'VideoPlayer\.(.*)$', x)
        if m:
            return str(p.get({'UniqueID(tmdb)': 'tmdb', 'TVShowTitle': 'show', 'Title': 'title', 'Season': 'season', 'Episode': 'episode'}.get(m[1], m[1]), ''))
        return {'Player.FilenameAndPath': p.get('file', ''), 'Player.Time': '1' if p else '', 'System.ProfileName': 'Master user', 'Player.Title': p.get('title', '')}.get(x, '')

    # -- the modules a script imports
    def fakes(self):
        me = self
        xbmc, gui, vfs, clock, threads = (types.ModuleType(n) for n in ('xbmc', 'xbmcgui', 'xbmcvfs', 'time', 'threading'))
        xbmc.LOGINFO = xbmc.LOGWARNING = xbmc.LOGERROR = xbmc.LOGDEBUG = 1
        xbmc.log = lambda *a: None
        xbmc.sleep = lambda ms: me.clock.sleep(ms / 1000.)
        xbmc.getInfoLabel, xbmc.getCondVisibility, xbmc.executebuiltin, xbmc.executeJSONRPC = me.label, me.vis, me.builtin, me.json
        xbmc.getSkinDir, xbmc.playSFX = lambda: 'skin.povil.onyx', lambda f: None

        class Monitor:
            def waitForAbort(self, s=0.):
                me.clock.sleep(s)
                return False

            def abortRequested(self):
                return False

        class Player:
            def stop(self):
                raise AssertionError("Python's own stop() freezes Kodi's picture for forty seconds when a clip of YouTube plays")

            def ask(self, f):
                if not me.film:
                    raise RuntimeError('Kodi is not playing any media file')
                return f()

            def getTime(self):
                return self.ask(me.at)

            def getTotalTime(self):
                return self.ask(lambda: me.film['total'])

            def getPlayingFile(self):
                return self.ask(lambda: me.film['file'])

            def seekTime(self, t):
                me.seek(t)

            def isPlayingVideo(self):
                return me.film is not None
        xbmc.Monitor, xbmc.Player = Monitor, Player

        class Window:
            def __init__(self, i=10000):
                pass

            def getProperty(self, k):
                return me.props.get(k, '')

            def setProperty(self, k, v):
                me.props[k] = str(v)

            def clearProperty(self, k):
                me.props.pop(k, None)

            def getControl(self, i):
                return types.SimpleNamespace(getFloat=lambda: float(me.slider or 0))

        class WindowXMLDialog:
            def __new__(cls, *a, **k):
                return object.__new__(cls)

            def __init__(self, xml='', *a, **k):
                self.xml, self.p, self.shown, self.modal, self.focus = xml, {}, False, False, 0

            def setProperty(self, k, v):
                self.p[k] = str(v)

            def getProperty(self, k):
                return self.p.get(k, '')

            def setFocusId(self, i):
                self.focus = i

            def getControl(self, i):
                raise RuntimeError('no such control')

            def close(self):
                self.shown = self.modal = False

            def doModal(self):
                self.shown = self.modal = True
                me.windows.append(self)
                self.onInit()
                while self.modal:
                    me.clock.sleep(.05)
                me.windows.remove(self)

        class Dialog:
            def notification(self, *a):
                me.said.append(a[1])

            def select(self, head, l):
                me.asked.append((head, l))
                return me.answers.pop(0)(head, l) if me.answers else -1
        gui.Window, gui.WindowXMLDialog, gui.Dialog = Window, WindowXMLDialog, Dialog
        vfs.translatePath = lambda p: str(me.folder / p.replace('special://', '').rstrip('/')) + ('/' if p.endswith('/') else '')

        class File:
            def __init__(self, p, mode='r'):
                self.p, self.mode = pathlib.Path(p), mode

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def read(self):
                return self.p.read_text(encoding='utf8') if self.p.exists() else ''

            def write(self, s):
                self.p.parent.mkdir(parents=True, exist_ok=True)
                self.p.write_text(s, encoding='utf8')
        vfs.File = File
        clock.__dict__.update({k: getattr(real, k) for k in ('mktime', 'struct_time', 'gmtime')})
        clock.time = clock.monotonic = lambda: me.clock.now
        clock.sleep = me.clock.sleep
        clock.localtime = lambda t=None: real.localtime(me.clock.now if t is None else t)
        clock.strftime = lambda f, t=None: real.strftime(f, t or clock.localtime())
        threads.__dict__.update({k: v for k, v in threading.__dict__.items() if not k.startswith('__')})

        class Thread:
            def __init__(self, target=None, args=(), daemon=None, **k):
                self.f, self.a, self.ended = target, args, None

            def start(self):
                self.ended = me.clock.start(self.f, *self.a)

            def is_alive(self):
                return self.ended is not None and not self.ended

            def join(self, timeout=None):
                while self.is_alive():
                    me.clock.sleep(.05)
        threads.Thread = Thread
        return dict(xbmc=xbmc, xbmcgui=gui, xbmcvfs=vfs, ask62=types.ModuleType('ask62')), dict(time=clock, threading=threads)

    def json(self, s):
        q = json.loads(s)
        m, p = q['method'], q.get('params', {})
        r = True
        if m == 'Application.GetProperties':
            r = dict(volume=self.volume)
        elif m == 'Application.SetVolume':
            r = self.volume = p['volume']
        elif m == 'Settings.SetSettingValue' and p['setting'] == 'audiooutput.passthrough':
            self.passes = p['value']
        return json.dumps(dict(id=1, result=r))

    def script(self, name, *also):
        """The script as Kodi starts it: a new interpreter every time. also = other scripts of the skin that it imports."""
        fakes, clocks = self.fakes()
        kept = {k: sys.modules.get(k) for k in list(fakes) + ['five_about', 'later62'] + list(also)}
        sys.modules.update(fakes)
        wrote, sys.dont_write_bytecode = sys.dont_write_bytecode, True          # (no compiled file may stay in the skin's folder: test_skin_onyx.py)
        try:
            for n in ('five_about', 'later62') + also + (name,):
                f = SKIN / 'scripts' / (n + '.py')
                spec = importlib.util.spec_from_file_location(n, f)
                m = importlib.util.module_from_spec(spec)
                sys.modules[n] = m
                spec.loader.exec_module(m)
                for k, v in clocks.items():
                    if hasattr(m, k):
                        setattr(m, k, v)
            return m
        finally:
            sys.dont_write_bytecode = wrote
            sys.modules.pop(name, None)
            for k, v in kept.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v

    def go(self, f, *a):
        """RunScript: the test does not wait for it."""
        return self.clock.start(f, *a)

    def window(self, name=''):
        return next((w for w in self.windows if w.shown and name in w.xml), None)
