# -*- coding: utf-8 -*-
"""Onyx 5: five5.py draws every film on the viewer's own device (draw5.py), and out5.py says when a film can be seen at home.
Nobody prepares anything for them, so they have to be right with a slow server, a full disk, a folder somebody emptied. Kodi, the network and the clock are stand-ins."""
import collections
import datetime
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import types
import unittest
from unittest import mock
import urllib.error

try:
    from PIL import Image, ImageDraw, ImageFilter
except ImportError:
    raise unittest.SkipTest('no Pillow here: the drawing is tried where there is one')

SKIN = Path(__file__).resolve().parents[1] / 'skin.povil.onyx'
SCRIPTS = SKIN / 'scripts'
CUT = '\u00a6'
PICTURE = 'https://image.example/t/p/w1280/%s.jpg'


def script(name, **stand_ins):
    spec = importlib.util.spec_from_file_location(name + '_five_under_test', SCRIPTS / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, stand_ins), mock.patch.object(sys, 'path', [str(SCRIPTS)] + sys.path), mock.patch.object(sys, 'dont_write_bytecode', True):
        spec.loader.exec_module(module)
    return module


def number(n):
    """The name of a picture, as TMDb gives them."""
    return ('p%d' % n).ljust(24, 'x')


class Clock:
    """The time of one script. A thread that waits for something lets it pass; nobody really waits."""
    def __init__(self):
        self.now = 1000.

    def monotonic(self):
        return self.now

    def time(self):
        return 1798000000 + self.now

    def sleep(self, n):
        self.now += n

    @staticmethod
    def strftime(form):
        return time.strftime(form)


class Turn:
    """threading.Condition for one thread: whoever waits is told at once that the time is over."""
    def __init__(self, clock):
        self.clock = clock

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def wait(self, n):
        self.clock.now += n

    def notify_all(self):
        pass


class Drawn:
    """draw5 without drawing: every part is a picture of a few points, and it says what was asked for."""
    HAVE = {}

    def __init__(self):
        self.asked, self.fail = [], None
        outer = self

        class Film:
            c, deep, why, sure, room, poster = (200, 150, 90), (60, 40, 20), '', True, None, None

            def __init__(self, picture, outline=None, name=''):
                self.mask, self.name = outline, name
                self.c = (200, 150, 90) if outline else (90, 90, 90)

            def part(self, p, size=(12, 8)):
                outer.asked.append((self.name, p, bool(self.mask)))
                if outer.fail:
                    outer.fail(self.name, p)
                return Image.new('RGBA', size, self.c + (255,))

            def small(self): return self.part('s')
            def giant(self): return self.part('b')
            def sky(self): return self.part('w')
            def air(self): return Image.new('RGBA', (4, 4))
            def floor(self): return Image.new('RGB', (4, 4))
            def name_(self): return None if self.name.startswith('?') else self.part('t')
        self.Film = Film

    @staticmethod
    def over(im):
        return 'a'

    @staticmethod
    def stone(im):
        return im.convert('LA').convert('RGBA')

    @staticmethod
    def ints(c):
        return tuple(int(x) for x in c)

    @staticmethod
    def save(im, path, kind=''):
        im.convert('RGB').save(path, 'JPEG') if kind.endswith('.jpg') else im.save(path, 'PNG')


class Device(unittest.TestCase):
    """One device with its folder. self.five is five5.py with the stand-ins."""
    @staticmethod
    def whole(name):
        return b'x' + {'.png': b'IEND\xaeB`\x82', '.jpg': b'\xff\xd9'}[name[-4:]]

    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.root = Path(box.name).as_posix() + '/onyx5/'
        self.props, self.said, self.labels, self.lines, self.free, self.full = {}, [], {}, [], 9 << 30, False
        self.skin, self.heard, self.set = 'skin.povil.onyx', [], set()
        window = types.SimpleNamespace(getProperty=lambda k: self.props.get(k, ''), setProperty=self.props.__setitem__, clearProperty=lambda k: self.props.pop(k, None))
        self.drawn = Drawn()
        outer = self

        class Monitor:
            def abortRequested(self):
                return False

            def waitForAbort(self, n):
                time.sleep(min(n, .02))
                return False

        def translate(path):
            return path.replace('special://temp/onyx5/', self.root).replace('special://skin/', SKIN.as_posix() + '/')
        self.xbmc = types.SimpleNamespace(LOGINFO=1, log=lambda t, level=1: outer.said.append(t), Monitor=Monitor, getInfoLabel=lambda k: outer.label(k), getCondVisibility=lambda c: outer.on(c), getSkinDir=lambda: outer.skin, playSFX=lambda f: outer.heard.append(f),
                                          getLocalizedString=lambda n: '-', executebuiltin=lambda *a: outer.lines.append(a[0]))
        self.modules = dict(xbmc=self.xbmc, xbmcgui=types.SimpleNamespace(Window=lambda n: window, getScreenWidth=lambda: 1920, getScreenHeight=lambda: 1080),
                            xbmcvfs=types.SimpleNamespace(translatePath=translate), ask62=types.ModuleType('ask62'), draw5=self.drawn,
                            later62=types.SimpleNamespace(opener=lambda met: self.server(met), picture=self.picture))
        self.five = script('five5', **self.modules)
        self.five.SHELF, self.five.LIVE = 'https://shelf.example/raw', 'https://live.example/cut'
        held = mock.patch.dict(sys.modules, {k: v for k, v in self.modules.items()})
        held.start()
        self.addCleanup(held.stop)
        usage = mock.patch.object(self.five.shutil, 'disk_usage', lambda p: types.SimpleNamespace(free=self.free))
        usage.start()
        self.addCleanup(usage.stop)

    def label(self, k):
        return self.labels.get(k, '')

    def on(self, condition):
        return any(k in condition for k in self.set)

    def picture(self, address):
        out = io.BytesIO()
        Image.new('RGB', (32, 18), (120, 90, 60)).save(out, 'JPEG')
        return out.getvalue()

    def server(self, met):
        raise AssertionError('nobody asks the network here')

    def film(self, n, kind='movie', name=None, picture=None):
        return self.five.Item((kind, str(n), '', PICTURE % number(n if picture is None else picture), '', '', '', name or 'film %d' % n, ''))

    def files(self):
        return set(os.listdir(self.root)) if os.path.isdir(self.root) else set()


OUTLINE = io.BytesIO()
Image.new('L', (32, 18), 255).save(OUTLINE, 'PNG')
OUTLINE = OUTLINE.getvalue()


class TheNetwork(Device):
    """The outlines lie on a shelf; whoever is not there is cut once for everybody, when somebody has looked at him for a while."""
    def setUp(self):
        super().setUp()
        self.clock = Clock()
        clock = mock.patch.object(self.five, 'time', self.clock)
        clock.start()
        self.addCleanup(clock.stop)
        os.makedirs(self.root)
        self.net = self.five.Net(lambda: None)
        self.net.turn = Turn(self.clock)
        self.asked, self.answer = [], lambda url: OUTLINE
        self.net.ask = True

        def load(url):
            self.asked.append((self.clock.now, url))
            self.clock.now += .2
            got = self.answer(url)
            if isinstance(got, int):
                raise urllib.error.HTTPError(url, got, 'no', {}, None)
            if isinstance(got, Exception):
                raise got
            return got
        self.net.load = load

    def pass_(self, seconds):
        until = self.clock.now + seconds
        while self.clock.now < until:
            self.net.one()

    def test_what_lies_on_the_shelf_is_fetched_once(self):
        names = [number(n) for n in range(5)]
        self.net.want(names)
        self.pass_(600)
        self.assertEqual([u.rsplit('/', 1)[1] for _, u in self.asked], [n + '.png' for n in names])
        self.assertTrue(all(u.startswith('https://shelf.example/raw/') for _, u in self.asked))
        self.assertTrue(all(self.net.got[n] == OUTLINE for n in names))

    def test_whoever_is_not_there_is_cut_only_when_somebody_looks_at_him(self):
        self.answer = lambda url: 404 if 'shelf' in url else OUTLINE
        a, b = number(1), number(2)
        self.net.want([a, b])
        self.pass_(3600)
        self.assertEqual(len(self.asked), 2, 'the shelf is asked once for each')
        self.assertEqual((self.net.off, self.net.today()), ({a, b}, 0))
        self.net.look(a)
        self.pass_(60)
        self.assertEqual([u for _, u in self.asked[2:]], ['https://live.example/cut/%s.png' % a])
        self.assertEqual((self.net.got[a], self.net.off, self.net.today()), (OUTLINE, {b}, 1))

    def test_nobody_in_the_picture_is_an_answer(self):
        self.answer = lambda url: 404
        a = number(1)
        self.net.want([a])
        self.net.look(a)
        self.pass_(3600)
        self.assertEqual(self.net.got[a], b'')
        self.assertEqual(len(self.asked), 2)

    def test_a_cutter_with_a_bad_hour(self):
        a = number(1)
        for code, most in ((503, 1), (429, 1), (500, 6), (OSError('no way there'), 6), (ValueError('not an outline'), 6)):
            with self.subTest(code=code):
                self.setUp()
                self.answer = lambda url: 404 if 'shelf' in url else code
                self.net.want([a])
                self.net.look(a)
                self.pass_(3600)
                live = [u for _, u in self.asked if 'live' in u]
                self.assertTrue(1 <= len(live) <= most, len(live))
                self.assertEqual(self.net.today(), len(live), 'every question counts, also one that was never answered')

    def test_so_many_a_day_and_not_more(self):
        self.answer = lambda url: 404 if 'shelf' in url else OUTLINE
        names = [number(n) for n in range(40)]
        self.net.want(names)
        self.pass_(60)
        for n in names:
            self.net.look(n)
            self.pass_(30)
        self.assertEqual(sum('live' in u for _, u in self.asked), self.five.DAILY)
        other = self.five.Net(lambda: None)
        self.assertEqual(other.today(), self.five.DAILY, 'Kodi started again: the same day')
        with open(self.root + 'live.json', encoding='utf8') as f:
            self.assertEqual(json.load(f)[1], self.five.DAILY)
        for broken in ('', '[]', '{"a": 1}', '["20250101", 25]', 'null'):
            Path(self.root + 'live.json').write_text(broken, encoding='utf8')
            self.assertEqual(other.today(), 0, broken)

    def test_a_shelf_with_a_bad_hour_is_asked_by_one_for_all(self):
        self.answer = lambda url: 503
        self.net.want([number(n) for n in range(32)])
        self.pass_(3600)
        self.assertLessEqual(len(self.asked), 12, 'and not once a minute for every film of the home')
        waits = [b[0] - a[0] for a, b in zip(self.asked, self.asked[1:])]
        self.assertEqual(waits, sorted(waits), 'longer every time')
        self.assertTrue(self.net.gone(number(1)), 'its sky stands there meanwhile')
        self.answer = lambda url: OUTLINE
        self.pass_(700)
        self.assertEqual((len(self.net.got), self.net.fails), (32, 0), 'and then all of them come')

    def test_a_thread_outlives_whatever_happens_in_it(self):
        turns = []

        def one():
            turns.append(1)
            if len(turns) == 4:
                self.net.end = True
            raise RuntimeError('odd')
        self.net.one = one
        self.net.run()
        self.assertEqual(len(turns), 4)

    def answers(self, parts, length=None):
        parts = list(parts)

        class Answer(io.BytesIO):
            headers = {} if length is None else {'Content-Length': str(length)}

            def read1(self, n):
                return parts.pop(0) if parts else b''
        return types.SimpleNamespace(open=lambda request, timeout: Answer())

    def test_only_a_whole_picture_is_an_outline(self):
        net = self.five.Net(lambda: None)
        for name, parts, length in (('whole', [OUTLINE[:20], OUTLINE[20:]], len(OUTLINE)), ('its length is not said', [OUTLINE], None)):
            net.ask = self.answers(parts, length)
            self.assertEqual(net.load('https://shelf.example/x.png'), OUTLINE, name)
        for name, parts, length in (('half of it', [OUTLINE[:60]], len(OUTLINE)), ('the page of a router', [b'<html>sign in</html>'], None), ('nothing', [], None), ('no end', [OUTLINE] + [b'x' * 32768] * 40, None)):
            net.ask = self.answers(parts, length)
            with self.assertRaises(ValueError, msg=name):
                net.load('https://shelf.example/x.png')

    def test_kodi_closes_while_a_server_is_being_reached(self):
        line, cut = object(), []
        net = self.five.Net(lambda: None)
        with mock.patch.object(net, 'cut', cut.append):
            net.met(line)
            net.stop()
            self.assertEqual(cut, [line], 'whoever listens wakes up at once')
            net.met(line)
            self.assertEqual(cut, [line, line], 'and whoever comes too late, too')


class TheDrawing(Device):
    """What is drawn, in which order, and what stays on the device."""
    def work(self, *outlines, off=()):
        w = self.five.Work()
        for n in outlines:
            w.net.got[number(n)] = OUTLINE
        w.net.off.update(number(n) for n in off)
        return w

    def draw(self, w, most=2000):
        """Everything that can be drawn now, on this thread. Returns what was drawn."""
        out = []
        while True:
            x = w.next()
            if x is None:
                return out
            self.assertLess(len(out), most, 'it never comes to an end')
            i, p = x
            out.append((i.key, p))
            try:
                if not w.twin(i, p):
                    w.one(i, p)
            except self.five.Later:
                w.bad.update({i.key + q: time.time() + 45 for q in 'sbw'})
            except Exception:
                w.bad[i.key + p] = time.time() + 60

    def test_a_film_is_drawn_once_and_is_there_after_the_next_start(self):
        w = self.work(1)
        w.want([(self.film(1), 'stbw')])
        self.assertEqual([p for _, p in self.draw(w)], ['s', 't', 'b', 'w'], 'whoever steps out first, then the name')
        self.assertEqual({f for f in self.files() if f != 'have.json'}, {'movie1' + x for x in ('_s.png', '_t.png', '_b.png', '_w.jpg', '_h.png', '_f.jpg')})
        again = self.work()
        again.want([(self.film(1), 'stbw')])
        self.assertEqual(self.draw(again), [])
        self.assertTrue(all(again.ready(self.film(1), p) for p in 'stbw'))
        # another picture, another name (a series in another language): drawn anew
        for other in (self.film(1, name='another name'), self.film(1, picture=9)):
            w = self.work(1, 9)
            w.want([(other, 's')])
            self.assertEqual(self.draw(w), [('movie1', 's')])

    def test_the_name_is_there_before_anybody_knows_who_stands_in_it(self):
        w, i = self.work(off=[1]), self.film(1)
        w.want([(i, 'stbw')])
        self.assertEqual([p for _, p in self.draw(w)], ['t', 'w'], 'its name and its sky')
        self.assertEqual(set(w.again(i)), {'t', 'w'})
        w.net.got[number(1)] = OUTLINE                       # somebody has looked at it, and it was cut
        w.want([(i, 'stbw')])
        self.assertTrue(w.ready(i, 't') and w.ready(i, 'w'), 'what stands there stays until the new one is done')
        self.assertEqual([p for _, p in self.draw(w)], ['s', 'b', 't', 'w'], 'first whoever is missing, then both once more, in the right light')
        self.assertEqual((w.again(i), self.draw(w)), ('', []))
        self.assertTrue(all(there for name, p, there in self.drawn.asked[-4:]))

    def test_seasons_and_episodes_take_what_their_series_has(self):
        w = self.work(7)
        series, season, episode = (self.five.Item((kind, '7', PICTURE % number(7), '', '', '', 'a series' if kind != 'tvshow' else '', 'a series', '')) for kind in ('tvshow', 'season', 'episode'))
        w.want([(series, 'stbw')])
        self.draw(w)
        n = len(self.drawn.asked)
        w.want([(season, 'stbw'), (episode, 'stbw')])
        self.draw(w)
        self.assertTrue(all(w.ready(i, p) for i in (season, episode) for p in 'stbw'))
        self.assertEqual(len(self.drawn.asked), n, 'copied, and nothing was drawn')

    def test_what_was_drawn_before_its_outline_came_is_copied_once(self):
        """A series in one row and its episode in another: both had their name and their sky before anybody knew who stands there. The one was drawn anew,
        the other took it over -- and took it over again, and again, a gigabyte a minute, for as long as it was wanted (the reviewer, 26 December 2026)."""
        w = self.work(off=[7])
        series, episode = (self.five.Item((kind, '7', PICTURE % number(7), '', '', '', 'a series' if kind != 'tvshow' else '', 'a series', '')) for kind in ('tvshow', 'episode'))
        w.want([(series, 'stbw'), (episode, 'stbw')])
        self.draw(w)
        self.assertEqual((set(w.again(series)), set(w.again(episode))), ({'t', 'w'}, {'t', 'w'}))
        w.net.got[number(7)] = OUTLINE
        for order in ([(series, 'stbw'), (episode, 'stbw')], [(episode, 'stbw'), (series, 'stbw')]):
            w.want(order)
            self.assertLessEqual(len(self.draw(w, 40)), 8, 'each part once for each of the two')
        self.assertEqual((w.again(series), w.again(episode)), ('', ''))
        self.assertEqual(sorted(w.have[episode.key]['is']), sorted('stbw'), 'and no part is counted twice')

    def test_the_power_goes_while_something_is_drawn(self):
        w = self.work(1, 2, 3, 4)
        w.want([(self.film(n), 'stbw') for n in (1, 2, 3, 4)])
        self.draw(w)
        os.remove(self.root + 'movie4_h.png')                      # one of the three files of a world never came to the disk
        Path(self.root + 'movie1_s.png').write_bytes(b'')          # the name of the file was on the disk before what is in it
        whole = Path(self.root + 'movie2_w.jpg').read_bytes()
        Path(self.root + 'movie2_w.jpg').write_bytes(whole[:len(whole) // 2])
        w = self.work(1, 2, 3, 4)
        self.assertEqual(set(w.have), {'movie3'})
        w.want([(self.film(n), 'stbw') for n in (1, 2, 3, 4)])
        self.assertEqual({k for k, _ in self.draw(w)}, {'movie1', 'movie2', 'movie4'}, 'only these three once more')
        self.assertTrue(os.path.isfile(self.root + 'movie4_h.png'))
        self.assertEqual(Path(self.root + 'movie2_w.jpg').read_bytes(), whole)

    def test_one_film_with_two_pictures_in_two_rows(self):
        w = self.work(1, 2)
        w.want([(self.film(1), 'stbw'), (self.film(1, picture=2), 'stbw')])
        self.assertEqual(len(self.draw(w, 20)), 4, 'the nearer one counts; the two do not take turns for ever')

    def test_little_room_and_what_is_on_the_screen_stays(self):
        w = self.work(*range(60))
        w.want([(self.film(n), 's') for n in range(60)])
        self.draw(w)
        self.assertEqual(sum(f.endswith('_s.png') for f in self.files()), 60)
        self.free = 100 << 20                               # the disk is nearly full
        near = [(self.film(n), 'stbw') for n in range(100, 156)]
        for i, _ in near:
            w.net.got[self.five.stem(i.look)] = OUTLINE
        w.want(near)
        self.assertLessEqual(len(self.draw(w, 300)), 4 * len(near), 'nothing is drawn and thrown away in a circle')
        self.assertTrue(all(w.ready(i, p) for i, _ in near for p in 'stbw'))
        self.assertFalse(any(w.ready(self.film(n), 's') for n in range(30)), 'the old ones went')
        with open(self.root + 'have.json', encoding='utf8') as f:
            self.assertEqual(set(json.load(f)['have']), set(w.have))

    def test_not_more_than_so_many(self):
        w = self.work()
        os.makedirs(self.root)
        with mock.patch.object(self.five, 'MOST', 30):
            for n in range(50):
                w.have['movie%d' % n] = {'of': 'x', 'n': 'n', 'is': 's', 'c': '', 'd': '', 't': n}
            w.kept()
        self.assertEqual(sorted(w.have, key=lambda k: int(k[5:])), ['movie%d' % n for n in range(20, 50)], 'who was looked at longest ago goes')

    def test_somebody_emptied_the_folder(self):
        w, i = self.work(1), self.film(1)
        w.want([(i, 'stbw')])
        self.draw(w)
        w.look(i)
        self.assertTrue(w.ready(i, 'b'), 'it is all there')
        shutil.rmtree(self.root)
        w.look(i)
        self.assertFalse(w.ready(i, 'b'))
        w.want([(i, 'stbw')])
        self.assertEqual(len(self.draw(w)), 4)
        self.assertIn('movie1_b.png', self.files())
        w.look(None)

    def test_a_full_disk_and_then_room_again(self):
        w, i = self.work(1), self.film(1)
        real = self.drawn.save

        def full(im, path, kind=''):
            raise OSError(28, 'No space left on device')
        self.drawn.save = full
        w.want([(i, 'stbw')])
        self.assertEqual(len(self.draw(w)), 4, 'each once, not in a circle')
        self.assertFalse(any(w.ready(i, p) for p in 'stbw'))
        self.drawn.save = real
        w.bad.clear()                                       # (a minute later)
        self.assertEqual(len(self.draw(w)), 4)
        self.assertTrue(all(w.ready(i, p) for p in 'stbw'))

    def test_what_an_older_version_drew_goes_and_nothing_else(self):
        os.makedirs(self.root)
        for n in ('movie5_s.png', 'movie5_w.jpg', 'name12_t.png', 'glass3_g.png', 'movie6_b.png.new', 'have.json', 'live.json', 'notes.txt'):
            Path(self.root + n).write_bytes(b'x')
        Path(self.root + 'have.json').write_text(json.dumps({'drawn': self.five.COLOURED - 1, 'have': {'movie5': {'of': 'x', 'n': 'n', 'is': 'sw', 't': 1}}}), encoding='utf8')
        self.assertEqual((self.five.Work().have, self.files()), ({}, {'have.json', 'live.json', 'notes.txt'}))
        # and what is told of but is not there is not believed
        for f in ('movie8_s.png', 'movie9_s.png', 'movie9_w.jpg', 'movie9_h.png', 'movie9_f.jpg'):
            Path(self.root + f).write_bytes(self.whole(f))
        one = {'of': 'x', 'n': 'n', 't': 1}
        Path(self.root + 'have.json').write_text(json.dumps({'drawn': self.five.DRAWN, 'have': {'movie8': dict(one, **{'is': 'sw'}), 'movie9': dict(one, **{'is': 'sw'}), 'name4': dict(one, **{'is': 't', 'no': 1})}}), encoding='utf8')
        self.assertEqual((set(self.five.Work().have), self.files() & {'movie8_s.png', 'movie9_s.png'}), ({'movie9', 'name4'}, {'movie9_s.png'}))
        for broken in ('', 'null', '[1]', '{"drawn": %d}' % self.five.DRAWN):
            Path(self.root + 'have.json').write_text(broken, encoding='utf8')
            self.assertEqual(self.five.Work().have, {}, broken)

    def test_what_was_drawn_is_there_at_the_next_start(self):
        """Seen in Kodi for Windows, 26 Dec 2026: a listing of the folder says 0 for the size of every file there. All the pictures were thrown away at every start, and drawn once more."""
        w = self.work(1, 2)
        w.want([(self.film(1), 'stbw'), (self.film(2), 's')])
        self.draw(w)
        names = sorted(os.listdir(self.root))
        real, gone = os.stat, self.root + 'movie2_s.png'

        class Nothing:
            """An entry of such a listing."""
            def __init__(self, name):
                self.name, self.path = name, str(name)

            def stat(self, follow_symlinks=True):
                return types.SimpleNamespace(st_size=0, st_mtime=time.time())
        with mock.patch.object(self.five.os, 'scandir', lambda p: [Nothing(n) for n in names]):
            again = self.five.Work()
        self.assertTrue(all(again.ready(self.film(1), p) for p in 'stbw') and again.ready(self.film(2), 's'))
        self.assertEqual(sorted(os.listdir(self.root)), names)

        def stat(path, *a, **k):          # one that goes in that very moment takes nobody with it
            if str(path) == gone:
                raise FileNotFoundError(path)
            return real(path, *a, **k)
        with mock.patch.object(self.five.os, 'stat', stat):
            there = self.five.lying()
        self.assertEqual(there, set(names) - {'movie2_s.png'})

    def test_the_figures_of_the_version_before_only_lose_their_colour(self):
        """5.0.0 drew whoever stands beside the chosen one in colour. Nothing is fetched or cut out again for that."""
        w = self.work(1, 2)
        w.want([(self.film(1), 'stbw'), (self.film(2), 's')])
        self.draw(w)
        about = json.loads(Path(self.root + 'have.json').read_text(encoding='utf8'))
        self.assertEqual(about['drawn'], self.five.DRAWN)
        red = Image.new('RGBA', (768, 526), (0, 0, 0, 0))
        red.paste((230, 40, 30, 255), (300, 200, 500, 526))
        for n in (1, 2):
            red.save(self.root + 'movie%d_s.png' % n)
        Path(self.root + 'movie2_s.png').write_bytes(b'\x89PNG and then nothing')
        Path(self.root + 'have.json').write_text(json.dumps(dict(about, drawn=self.five.COLOURED)), encoding='utf8')
        w = self.five.Work()          # (no outline is at hand, and none is on its way)
        w.want([(self.film(1), 'stbw'), (self.film(2), 's')])
        self.assertEqual([w.ready(self.film(1), p) for p in 'stbw'], [False, True, True, True], 'the poster stands there for a moment')
        self.assertNotIn(number(1), w.net.wish)
        self.assertEqual(self.draw(w)[0], ('movie1', 's'))
        self.assertTrue(w.ready(self.film(1), 's'))
        with Image.open(self.root + 'movie1_s.png') as im:
            r, g, b, a = im.getpixel((400, 400))
            self.assertTrue(r == g == b and 40 < r < 100 and a == 255, (r, g, b, a))
            self.assertEqual(im.getpixel((100, 100))[3], 0)
        self.assertFalse(w.ready(self.film(2), 's'), 'half a file is no figure')
        w.net.got[number(2)] = OUTLINE
        w.bad.clear()
        w.want([(self.film(2), 's')])
        self.assertEqual(self.draw(w), [('movie2', 's')])
        self.assertTrue(w.ready(self.film(2), 's'))
        again = self.five.Work()
        self.assertTrue(again.ready(self.film(1), 's') and again.ready(self.film(2), 's') and not any('was' in h for h in again.have.values()))
        # and if that was not written down: what has lost its colours keeps the light it has left
        stone = Path(self.root + 'movie1_s.png').read_bytes()
        about = json.loads(Path(self.root + 'have.json').read_text(encoding='utf8'))
        Path(self.root + 'have.json').write_text(json.dumps(dict(about, drawn=self.five.COLOURED)), encoding='utf8')
        w = self.five.Work()
        w.want([(self.film(1), 's')])
        self.assertEqual(self.draw(w), [('movie1', 's')])
        self.assertTrue(w.ready(self.film(1), 's'))
        self.assertEqual(Path(self.root + 'movie1_s.png').read_bytes(), stone)

    def test_a_name_in_letters_nobody_has_cut(self):
        w, i = self.work(1), self.film(1, name='?')
        w.want([(i, 'stbw')])
        self.draw(w)
        self.assertTrue(w.ready(i, 't'))
        self.assertEqual(w.have['movie1']['no'], 1, 'the skin writes this one itself')
        self.assertNotIn('movie1_t.png', self.files())
        self.assertTrue(self.five.Work().ready(i, 't'), 'also after the next start')

    def test_the_first_miss_costs_a_minute_and_not_ten(self):
        w = self.work(1)
        self.drawn.fail = lambda name, p: (_ for _ in ()).throw(OSError('the picture did not come'))
        w.want([(self.film(1), 's')])
        w.net.start = lambda: None
        with mock.patch.object(w.wake, 'wait', lambda n: setattr(w, 'end', True)):
            w.run()
            self.assertAlmostEqual(w.bad['movie1s'] - time.time(), 60, delta=3)
            w.end = False
            w.bad['movie1s'] = time.time() - 1
            w.run()
            self.assertAlmostEqual(w.bad['movie1s'] - time.time(), 600, delta=3)


class TheLoop(Device):
    """five5.loop on a home that is one line of text."""
    def said_(self, i, row=5011):
        return CUT.join(('said', str(row), '1', '10', '', i.name))

    def runs(self, item, outline=True, seconds=6., until=lambda p: False, now=(None, None), **more):
        said = self.said_(item, **more)
        t0, mon = time.monotonic(), self.five.Mon()
        self.props['inf.seen'] = '1'
        real = self.five.Work

        def work():
            w = real()
            w.net.start = lambda: None
            if outline:
                w.net.got[self.five.stem(item.look)] = OUTLINE
            else:
                w.net.off.add(self.five.stem(item.look))
            self.last = w
            return w

        def label(k):
            if time.monotonic() - t0 > seconds or until(self.props):
                mon.end = True
            if k == self.five.ASK:
                return '\n'.join((self.props.get('five.run', ''), self.props.get('inf.seen', ''), said))
            if k == self.five.SAID:
                return said
            return ''
        self.label = label
        with mock.patch.object(self.five, 'Work', work), mock.patch.object(self.five, 'places', lambda row, ns: [item if n == 0 else None for n in ns]), \
                mock.patch.object(self.five.out5, 'Out', lambda log: types.SimpleNamespace(now=now, day=time.strftime('%j'), want=lambda k: None, stop=lambda: None)):
            self.props['five.run'] = 'me'
            self.five.loop('me', mon)
        self.last.join(5)
        self.assertFalse(self.last.is_alive(), 'the thread that draws ends with the loop')
        return said

    def test_the_name_falls_when_the_range_stands(self):
        i = self.film(1)
        said = self.runs(i, until=lambda p: p.get('five.at') and i.fan in p.get('five.b', '') and i.fan in p.get('five.w', ''))
        self.assertEqual((self.props['five.at'], self.props['five.t']), (said, 'special://temp/onyx5/movie1_t.png'))
        for p in 'sbw':
            self.assertEqual(self.props['five.' + p], i.fan)
        self.assertEqual((self.props['five.n'], self.props['five.odd']), (i.fan, ''))
        self.assertEqual(self.props['five.sky'], 'special://temp/onyx5/movie1_w.jpg', 'the sky that stays while the next window opens')

    def test_a_name_that_comes_to_stand_is_heard_once(self):
        i, there = self.film(1), lambda p: p.get('five.at') and time.monotonic() > self.at + .4
        for setting, want in ((None, 1), ('Onyx5Quiet', 0), ('Night5', 0)):
            with self.subTest(setting=setting), mock.patch.object(self.five.os.path, 'isfile', lambda n, real=os.path.isfile: n.endswith('land.wav') or real(n)):
                self.heard, self.set, self.at = [], {'Skin.HasSetting(%s)' % setting} if setting else set(), time.monotonic()
                self.props.clear()
                self.runs(i, until=there)
                self.assertEqual([h.rpartition('/')[2] for h in self.heard], ['land.wav'] * want)

    def test_whoever_chose_another_skin_hears_no_more_of_us(self):
        for now in ((None, None), None):          # (None: something goes wrong in every single round)
            with self.subTest(now=now):
                self.skin, t = 'skin.estuary', time.monotonic()
                self.runs(self.film(1), seconds=30, now=now)
                self.assertLess(time.monotonic() - t, 12, 'the loop ends by itself')

    def test_back_to_the_one_before_while_the_next_name_was_already_on_its_way(self):
        """Right, a third of a second, and left again: the letters had been changed for the neighbour's, but nobody had said that the name before was no longer true. It stood over the wrong film until the next move."""
        one, two = self.film(1), self.film(2)
        lines = {i.key: self.said_(i) for i in (one, two)}
        t0, mon, seen = time.monotonic(), self.five.Mon(), {'who': one, 'back': 0}
        self.props['inf.seen'] = '1'
        real = self.five.Work

        def work():
            w = self.last = real()
            w.net.start = lambda: None
            for i in (one, two):
                w.net.got[self.five.stem(i.look)] = OUTLINE
            return w

        def label(k):
            now, p = time.monotonic(), self.props
            if seen['who'] is one and not seen['back'] and p.get('five.at') == lines['movie1'] and self.last.ready(two, 't'):
                seen['who'] = two
            elif seen['who'] is two and p.get('five.t', '').endswith('movie2_t.png'):
                seen.update(who=one, back=now)
            if now - t0 > 12 or seen['back'] and now - seen['back'] > 1.2:
                mon.end = True
            said = lines[seen['who'].key]
            return '\n'.join((p.get('five.run', ''), p.get('inf.seen', ''), said)) if k == self.five.ASK else said if k == self.five.SAID else ''
        self.label = label
        with mock.patch.object(self.five, 'Work', work), mock.patch.object(self.five, 'places', lambda row, ns: [seen['who'] if n == 0 else two if n == 1 else None for n in ns]), \
                mock.patch.object(self.five.out5, 'Out', lambda log: types.SimpleNamespace(now=(None, None), day=time.strftime('%j'), want=lambda k: None, stop=lambda: None)):
            self.props['five.run'] = 'me'
            self.five.loop('me', mon)
        self.last.join(5)
        self.assertTrue(seen['back'], 'both moves were made')
        self.assertEqual((self.props['five.at'], self.props['five.t']), (lines['movie1'], 'special://temp/onyx5/movie1_t.png'))

    def test_nobody_has_met_it_yet(self):
        i = self.film(1)
        self.runs(i, outline=False, until=lambda p: p.get('five.at') and i.fan in p.get('five.w', ''))
        self.assertEqual((self.props['five.w'], self.props.get('five.s', ''), self.props.get('five.b', '')), (i.fan, '', ''), 'its sky and its name; its poster stands there as a tower')

    def test_letters_nobody_has_cut_are_left_to_the_skin(self):
        i = self.film(1, name='?')
        self.runs(i, seconds=2.5)
        self.assertEqual((self.props.get('five.at', ''), self.props.get('five.n', ''), self.props.get('five.n1', '')), ('', '', ''))

    def test_no_letters_on_a_full_disk(self):
        def full(im, path, kind=''):
            raise OSError(28, 'No space left on device')
        self.drawn.save = full
        i = self.five.Thing('net', 'blue', 'a question')
        with mock.patch.object(self.five.Work, 'place', lambda w, i, d: self.drawn.Film(None, None, i.name)):
            t = CUT.join(('gate', '8896', 'x', '', '', 'a question', '', 'net', 'blue'))
            with mock.patch.object(self, 'said_', lambda i, **k: t):
                i.look = i.look
                self.runs(i, seconds=2.5)
        self.assertEqual((self.props.get('five.at', ''), self.props.get('five.n1', '')), ('', ''), 'the skin writes the name itself')

    def test_another_one_of_us_has_begun(self):
        i, mon = self.film(1), self.five.Mon()
        self.label = lambda k: '\n'.join(('somebody else', '1', self.said_(i)))
        with mock.patch.object(self.five.out5, 'Out', lambda log: types.SimpleNamespace(now=(None, None), day=time.strftime('%j'), want=lambda k: None, stop=lambda: None)):
            t = time.monotonic()
            self.five.loop('me', mon)
        self.assertLess(time.monotonic() - t, 3)

    def test_kodi_is_closing_already(self):
        self.props['five.quit'] = '1'
        with mock.patch.object(self.five, 'loop', side_effect=AssertionError):
            self.five.main()


class TheScreen(Device):
    def test_a_phone_is_wider_than_a_television(self):
        for size, kept, told in (((1920, 1080), '', []), ((3840, 2160), 'b', ['Skin.Reset(Wide5)']), ((2400, 1080), '', ['Skin.SetString(Wide5,b)']), ((2400, 1080), 'b', []), ((1280, 800), '', []), ((0, 0), '', [])):
            self.lines.clear()
            self.labels['Skin.String(Wide5)'] = kept
            with mock.patch.multiple(self.five.xbmcgui, getScreenWidth=lambda: size[0], getScreenHeight=lambda: size[1]):
                self.five.wide()
            self.assertEqual(self.lines, told, (size, kept))


class TheRealThing(unittest.TestCase):
    """draw5.py itself, on a picture that nobody owns: a hill, a light, and somebody who stands before them."""
    @classmethod
    def setUpClass(cls):
        cls.draw = script('draw5')
        cls.picture = Image.new('RGB', (1280, 720))
        d = ImageDraw.Draw(cls.picture)
        for y in range(720):
            d.line((0, y, 1280, y), fill=(30 + y // 6, 50 + y // 9, 120 - y // 12))
        d.ellipse((900, 80, 1040, 220), fill=(255, 220, 150))
        cls.outline = Image.new('L', (640, 360))
        for im, k in ((cls.picture, 1), (cls.outline, .5)):
            f = ImageDraw.Draw(im)
            ink = (190, 60, 40) if k == 1 else 255
            f.ellipse([k * x for x in (520, 90, 680, 260)], fill=ink)
            f.rounded_rectangle([k * x for x in (430, 240, 770, 719)], int(60 * k), fill=ink)

    def test_everything_a_film_needs(self):
        d = self.draw
        f = d.Film(self.picture.copy(), self.outline.copy(), 'שם של סרט')
        f.sure = True
        small, giant, sky, air, floor, name = f.small(), f.giant(), f.sky(), f.air(), f.floor(), f.name_()
        self.assertEqual([im.size for im in (small, giant, sky, floor, name)], [(768, 526), (1240, 850), (960, 350), (990, 190), (1920, 480)])
        self.assertEqual((small.mode, giant.mode, name.mode), ('RGBA',) * 3)
        a = giant.getchannel('A')
        self.assertGreater(a.getbbox()[3] - a.getbbox()[1], 600, 'as high as a mountain')
        r, g, b = giant.convert('RGB').crop((560, 500, 680, 620)).resize((1, 1)).getpixel((0, 0))
        self.assertGreater(r, max(g, b), 'and still in the colours of the film')
        self.assertLessEqual(set(self.draw.over(small)), set('abcd'))
        r, g, b, a = small.split()          # whoever is not chosen has no colour of its own, and is darker than in the light
        self.assertTrue(r.tobytes() == g.tobytes() == b.tobytes() and max(a.tobytes()) > 200)
        self.assertGreater(name.getchannel('A').getbbox()[2] - name.getchannel('A').getbbox()[0], 500)
        box = io.BytesIO()
        with tempfile.TemporaryDirectory() as root:
            for kind, im in (('_w.jpg', sky), ('_f.jpg', floor), ('_b.png', giant), ('_t.png', name)):
                path = os.path.join(root, 'x' + kind)
                d.save(im, path, kind)
                with Image.open(path) as back:
                    self.assertEqual((back.format, back.size), ('JPEG' if kind.endswith('.jpg') else 'PNG', im.size), kind)
                self.assertLess(os.path.getsize(path), 2 << 20)
        del box

    def test_somebody_in_the_dark_keeps_his_colours(self):
        """Two hands in a dark film: where the outline is soft the colours come from further inside. Where next to nothing of them is in a place they were guessed, and red and yellow squares stood there."""
        d = self.draw
        dark, out = Image.new('RGB', (1280, 720), (4, 5, 6)), Image.new('L', (1280, 720), 0)
        for im, ink, dim in ((dark, (26, 19, 14), (12, 9, 7)), (out, 255, 120)):
            f = ImageDraw.Draw(im)
            f.rounded_rectangle((480, 60, 900, 719), 120, fill=ink)
            f.rectangle((380, 300, 520, 430), fill=dim)             # the other hand, hardly to be seen: only a few spots of it are sure
            for y in range(306, 424, 24):
                for x in range(386, 470, 24):
                    f.rectangle((x, y, x + 7, y + 7), fill=ink)
        giant = d.Film(dark, out, 'x').giant()
        few, seen = giant.convert('RGB').resize((310, 212)).tobytes(), giant.getchannel('A').resize((310, 212)).tobytes()
        loud = [max(few[3 * i:3 * i + 3]) - min(few[3 * i:3 * i + 3]) for i in range(310 * 170) if seen[i] > 30]
        self.assertGreater(len(loud), 5000)
        self.assertLess(max(loud), 40, 'a dark film has no loud colours')

    def test_nobody_knows_whether_that_is_still_them(self):
        """A cloud of stars, a bell, the inside of an eye: whoever cut it out was not sure over most of it. Then the film's poster stands there, as high as a tower."""
        d = self.draw
        out = Image.new('L', (640, 360), 0)
        f = ImageDraw.Draw(out)
        f.rectangle((200, 20, 460, 359), fill=150)
        self.assertEqual(d.stands(out)[2], 'not sure')
        f.rectangle((200, 20, 460, 359), fill=255)
        self.assertEqual(d.stands(out)[2], '')
        soft = out.filter(ImageFilter.GaussianBlur(4))
        self.assertEqual(d.stands(soft)[2], '', 'hair and a soft edge are nothing unusual')

    def test_the_sky_before_anybody_knows_who_stands_there(self):
        """The same light, and nobody to be seen in it: whoever steps out later would stand there twice."""
        d = self.draw
        f = d.Film(self.picture.copy(), None, 'x')
        f.sure = False
        sky = f.sky().convert('L')
        w, h = sky.size
        row = [sky.getpixel((x, h // 2)) for x in range(0, w, 8)]
        self.assertLess(max(abs(a - b) for a, b in zip(row, row[1:])), 14, 'no edge of anybody')

    def test_names_of_every_kind(self):
        d = self.draw
        pic = self.picture.copy()
        for name in ('א', 'שם', 'שם ארוך מאוד של סרט שאין לו סוף ולא נגמר אף פעם בשורה אחת', 'The Bear', '1917', '9-1-1', 'מלחמת הכוכבים: פרק 4', 'WALL·E', 'Amélie', "Ocean's 8", 'ונו"א & Co.'):
            im = d.Film(pic, None, name).name_()
            self.assertIsNotNone(im, name)
            self.assertEqual(im.size, (1920, 480), name)
            x0, y0, x1, y1 = im.getchannel('A').getbbox()
            self.assertTrue(x0 >= 0 and x1 <= 1920 and x1 - x0 > 40, name)
        for name in ('기생충', '千と千尋の神隠し', 'ก', ''):
            self.assertIsNone(d.Film(pic, None, name).name_(), name)

    def test_the_kit_is_whole(self):
        with open(SCRIPTS / 'kit/things.json', encoding='utf8') as f:
            worlds = json.load(f)['worlds']
        things = SKIN / 'media/povil/five/t'
        for w in worlds:
            self.assertTrue((things / ('w_%s.jpg' % w)).is_file() and (things / ('h_%s.png' % w)).is_file(), w)
        with open(SCRIPTS / 'kit/signs.json', encoding='utf8') as f:
            signs = json.load(f)
        self.assertGreater(len(signs), 20)
        for word, thing, world in signs:
            self.assertIn(world, worlds, word)
            self.assertTrue((things / (thing + '_b.png')).is_file() and (things / (thing + '_s.png')).is_file(), word)


class AtHome(unittest.TestCase):
    """out5.py: can it be seen well at home by now, and when does the next episode come."""
    @classmethod
    def setUpClass(cls):
        cls.out = script('out5')

    def test_what_is_said(self):
        today, at = datetime.date(2026, 12, 26), lambda n: (datetime.date(2026, 12, 26) + datetime.timedelta(days=n)).isoformat()
        for kind, d, want in (
                ('movie', dict(c=at(-60), h=at(-11)), ('home', 'כבר בבית', 'עותק טוב מ־15 בדצמבר', False)),
                ('movie', dict(c=at(-60), h=at(-1)), ('home', 'כבר בבית', 'עותק טוב מאתמול', False)),
                ('movie', dict(h=at(-100)), ('home', 'כבר בבית', 'עותק טוב מ־17 בספטמבר', True)),
                ('movie', dict(h=at(-300)), None),
                ('movie', dict(c=at(-3), h=at(19)), ('reel', 'עדיין בקולנוע', 'עותק טוב בעוד 19 ימים', False)),
                ('movie', dict(c=at(-3)), ('reel', 'עדיין בקולנוע', 'אין עדיין תאריך לעותק טוב', False)),
                ('movie', dict(c=at(-300)), None),
                ('movie', dict(c=at(1)), ('week', 'עוד לא יצא', 'בקולנוע מחר', False)),
                ('movie', {}, None),
                ('tvshow', dict(n=at(5), e=4, q=2, l=at(-9), s='Returning Series'), ('week', 'פרק חדש', 'ביום חמישי', False)),
                ('tvshow', dict(n=at(0), e=4, q=2, l=at(-1), s='Returning Series'), ('week', 'פרק חדש', 'היום', False)),
                ('tvshow', dict(n=at(20), e=1, q=3, l=at(-200), s='Returning Series'), ('week', 'עונה 3 מתחילה', 'בעוד 20 ימים', False)),
                ('tvshow', dict(n=at(6), e=5, q=2, l=at(-1), s='Returning Series'), ('live', 'יש פרק חדש', 'מאתמול', False)),
                ('tvshow', dict(l=at(-300), s='Ended', m=1), ('check', 'הסדרה הסתיימה', 'עונה אחת', True)),
                ('tvshow', dict(l=at(-300), s='Ended', m=2), ('check', 'הסדרה הסתיימה', 'שתי עונות', True)),
                ('tvshow', dict(l=at(-300), s='Canceled', m=5), ('check', 'הסדרה בוטלה', 'אחרי 5 עונות', True)),
                ('tvshow', dict(l=at(-300), s='Returning Series', m=5), ('week', 'העונה הבאה', 'אין עדיין תאריך', True)),
                ('tvshow', {}, None)):
            self.assertEqual(self.out.told(kind, d, today), want, (kind, d))

    def test_an_answer_of_yesterday(self):
        """What was asked before midnight: the episode "of tomorrow" is out by now, and the season goes on."""
        today, at = datetime.date(2026, 12, 26), lambda n: (datetime.date(2026, 12, 26) + datetime.timedelta(days=n)).isoformat()
        self.assertEqual(self.out.told('tvshow', dict(n=at(-1), e=5, q=2, l=at(-8), s='Returning Series', m=2), today), ('live', 'יש פרק חדש', 'מאתמול', False))

    def test_the_day_is_the_one_pov_counts(self):
        """The episode's own line on the home says POV's day; the strip beside it must not say another (seen on 26 December 2026: "comes out on the 28th" next to "tomorrow")."""
        today, ep = datetime.date(2026, 12, 26), lambda s, n=9, q=2: dict(air_date=s, episode_number=n, season_number=q)
        for lands, offset, want in (([67], 0, 'ביום שני'), ([], 0, 'ביום שני'), ([213], 0, 'מחר'), ([213, 49], 0, 'ביום שני'), ([67], -6, 'מחר')):
            d = self.out.series(dict(next_episode_to_air=ep('2026-12-27'), last_episode_to_air=ep('2026-12-20', 8), status='Returning Series', networks=[dict(id=n) for n in lands]), offset)
            told = self.out.told('tvshow', d, today)
            self.assertEqual(told, ('week', 'פרק חדש', 'מחרתיים' if want == 'ביום שני' else want, False), (lands, offset))
        # on in America this evening: TMDb calls it the last one already, here it comes tomorrow
        d = self.out.series(dict(next_episode_to_air=ep('2027-01-02', 2, 3), last_episode_to_air=ep('2026-12-26', 1, 3), status='Returning Series'))
        self.assertEqual(self.out.told('tvshow', d, today), ('week', 'עונה 3 מתחילה', 'מחר', False))
        self.assertEqual(self.out.told('tvshow', d, today + datetime.timedelta(days=1)), ('live', 'יש פרק חדש', 'מהיום', False))
        self.assertEqual(self.out.told('tvshow', self.out.series(dict(last_episode_to_air=ep('soon'), networks=[None])), today), None)

    def test_midnight_goes_by_while_it_stands_there(self):
        """Kodi stays open on one series for two days: "tomorrow" becomes "today" without anybody moving."""
        o, day, asked = self.out.Out(lambda *a: None), ['360'], []
        o.read, o.ask = object(), lambda key: asked.append(day[0]) or day[0]
        with mock.patch.object(self.out.time, 'strftime', lambda *a: day[0]):
            try:
                for d in ('360', '360', '361', '361'):
                    day[0] = d
                    o.want('tvshow1')
                    end = time.time() + 5
                    while o.now != ('tvshow1', d) and time.time() < end:
                        time.sleep(.01)
                    self.assertEqual(o.now, ('tvshow1', d))
            finally:
                o.stop()
        self.assertEqual(asked, ['360', '361'], 'once a day')

    def test_the_first_day_anywhere(self):
        raw = {'results': [{'release_dates': [{'type': 3, 'release_date': '2026-10-22T00:00:00.000Z'}, {'type': 4, 'release_date': '2026-12-20T00:00:00.000Z'}]},
                           {'release_dates': [{'type': 1, 'release_date': '2026-09-01'}, {'type': 2, 'release_date': '2026-10-20'}, {'type': 5, 'release_date': 'soon'}]}, {}]}
        self.assertEqual(self.out.film(raw), {'c': '2026-10-20', 'h': '2026-12-20'})
        self.assertEqual((self.out.film({}), self.out.film({'results': None})), ({}, {}))


if __name__ == '__main__':
    unittest.main()
