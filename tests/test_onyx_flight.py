"""The flight from film to film ("what do we watch tonight", "surprise me", "this or that"): in every film hangs a window with the
next one in it, and the camera flies through them. scripts/dive62.py draws the films on the device, the windows move them.
And the way in which the skin's scripts ask Kodi for something (scripts/ask62.py): Kodi 21 can fall over a question that is new.
"""
import ast
import contextlib
import importlib.util
import io
import json
import re
import sys
import tempfile
import threading
import time
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from onyx_looks import LOOKS, opened

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / 'skin.povil.onyx'
WINDOWS = SKIN / 'resources/skins/Default/1080i'
STAGE = (96, 200, 1728, 646)            # the window in the onyx: left, top, width, height

bytecode = mock.patch.object(sys, 'dont_write_bytecode', True)


def setUpModule():
    bytecode.start()


def tearDownModule():
    bytecode.stop()


def script(name, **stand_ins):
    spec = importlib.util.spec_from_file_location(name + '_under_test', SKIN / ('scripts/%s.py' % name))
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, stand_ins), mock.patch.object(sys, 'path', [str(SKIN / 'scripts')] + sys.path):
        spec.loader.exec_module(module)
    return module


class Kodi:
    """As much of Kodi as the flight asks for: the home's properties, the films in its rows, and what holds at the moment."""
    def __init__(self, folder):
        self.temp, self.said, self.true, self.rows, self.read, self.broken = Path(folder), {}, set(), {}, [], set()
        self.tells, self.done = {}, []          # what else it answers, and what it was told to do
        window = types.SimpleNamespace(getProperty=lambda k: self.said.get(k, ''), setProperty=lambda k, v: self.said.__setitem__(k, v),
                                       clearProperty=lambda k: self.said.pop(k, None))
        self.xbmc = types.SimpleNamespace(getInfoLabel=self.label, getCondVisibility=lambda c: c in self.true, executebuiltin=self.done.append, log=lambda *a: None, LOGINFO=1, LOGWARNING=2, Monitor=object)
        self.gui = types.SimpleNamespace(Window=lambda n: window)
        self.vfs = types.SimpleNamespace(translatePath=self.path, exists=lambda p: Path(self.path(p)).exists())

    def path(self, p):
        for here, there in (('special://temp/', str(self.temp) + '/temp/'), ('special://profile/addon_data/skin.povil.onyx/', str(self.temp) + '/data/'), ('special://skin/', str(SKIN) + '/')):
            if p.startswith(here):
                return there + p[len(here):]
        return p

    def label(self, text):
        if '$INFO[' not in text:
            return self.tells.get(text, '')
        return re.sub(r'\$INFO\[Container\((\d+)\)\.ListItemAbsolute\((\d+)\)\.Art\(([\w.]+)\)\]', lambda m: self.rows.get((int(m[1]), int(m[2])), '') if m[3] == 'fanart' else '', text)


def film(name):
    return 'https://image.tmdb.org/t/p/w1280/%s.jpg' % name


class Flying(unittest.TestCase):
    """dive62.py on a small home: five rows of films, of which some are known to the skin."""
    @classmethod
    def setUpClass(cls):
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            raise unittest.SkipTest('Pillow (tests/requirements.txt)')
        cls.Image, cls.ImageDraw = Image, ImageDraw

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        others = set(threading.enumerate())             # (whoever still draws has to be done before the folder goes)
        self.addCleanup(lambda: [t.join(6) for t in set(threading.enumerate()) - others])
        self.kodi = Kodi(folder.name)
        (self.kodi.temp / 'data/deep').mkdir(parents=True)
        parts = dict(xbmc=self.kodi.xbmc, xbmcgui=self.kodi.gui, xbmcvfs=self.kodi.vfs)
        later = types.SimpleNamespace(LINE=re.compile(r'^[LR][012][01][0-9A-F]{6}[0-9a-f][LR-]$'), Later=None, picture=self.picture)
        self.deep = script('deep62', later62=later, ask62=types.ModuleType('ask62'), **parts)
        self.sut = script('dive62', later62=later, deep62=self.deep, **parts)
        self.kodi.said['d.for'] = film('first')
        for r in range(5011, 5016):
            for i in range(1, 8):
                self.kodi.rows[r, i] = film('f%d%d' % (r - 5010, i))
        self.about = {'f%d%d' % (r, i): 'R01A1B2C30-' for r in range(1, 6) for i in range(1, 3)}
        self.about['first'] = 'L013344550-'
        self.put = {}

    def picture(self, p):
        name = p.rsplit('/', 1)[-1].split('.')[0]
        self.kodi.read.append(name)
        if name in self.kodi.broken:
            raise OSError('no network')
        if p.startswith('special://'):
            return Path(self.kodi.path(p)).read_bytes()
        out = io.BytesIO()
        self.Image.new('RGB', (1280, 720), (30, 60, 120)).save(out, 'JPEG')
        return out.getvalue()

    def outline(self, name, box=(180, 60, 540, 700)):
        """Somebody round in this part of the picture; an outline is kept 960 wide."""
        a = self.Image.new('L', (1280, 720), 0)
        self.ImageDraw.Draw(a).ellipse(box, fill=255)
        im = self.Image.merge('LA', (self.Image.new('L', a.size, 255), a)).resize((960, 540))
        im.save(self.kodi.temp / 'data/deep' / (name + '.png'))
        im.resize((160, 90)).save(self.kodi.temp / 'data/deep' / (name + 's.png'))
        self.about[name] = 'R01A1B2C30-'

    def flight(self, n=5):
        return self.sut.Flight(lambda **k: self.put.update(k), self.about, n=n)

    def way(self):
        return [film('f%d%d' % (r, i)) for r in range(1, 6) for i in range(1, 3)]

    def files(self):
        here = self.kodi.temp / 'temp/onyx'
        return sorted(f.name for f in here.iterdir()) if here.exists() else []

    # ---- what is drawn

    def test_a_film_is_drawn_as_its_window_and_whoever_stands_in_it(self):
        self.outline('first')
        window, room, who, colour, side, took = self.sut.stop(film('first'), self.about, 'v_x_0')
        look = {k: self.Image.open(self.kodi.path(p)) for k, p in (('window', window), ('room', room), ('who', who))}
        self.assertEqual((look['window'].size, look['room'].size, look['who'].size), ((864, 323), (864, 323), (960, 600)))
        self.assertEqual((colour, side), ('FFA1B2C3', 'R'))
        self.assertGreater(took, 0)
        seen = look['who'].getchannel('A')
        self.assertGreater(seen.getpixel((270, 300)), 200, 'they stand here')
        self.assertLess(seen.getpixel((800, 300)), 10, 'and nobody there')

    def test_nobody_is_left_behind_in_the_window_they_step_out_of(self):
        """Whoever stands in the picture is painted over with what lies round them, or they would be seen twice."""
        im = self.Image.new('RGB', (960, 540), (40, 90, 160))
        a = self.Image.new('L', im.size, 0)
        for d, colour in ((self.ImageDraw.Draw(im), (250, 40, 40)), (self.ImageDraw.Draw(a), 255)):
            d.rectangle((200, 120, 400, 540), fill=colour)
        room = self.sut.empty(im, a)
        r, g, b = room.getpixel((300, 330))
        self.assertLess(abs(r - 40) + abs(g - 90) + abs(b - 160), 40, 'the wall, and not somebody')
        self.assertEqual(room.getpixel((800, 100)), (40, 90, 160), 'the rest stays as it is')

    def test_whoever_is_cut_off_straight_stays_in_the_picture(self):
        """An outline that ends in a long straight line ends there only because the words begin. On the way that would be seen."""
        im, a = self.Image.new('RGB', (960, 540)), self.Image.new('L', (960, 540), 0)
        self.assertIsNone(self.sut.empty(im, a), 'nobody at all')
        self.ImageDraw.Draw(a).rectangle((0, 60, 500, 540), fill=255)
        self.assertIsNone(self.sut.empty(im, a, self.sut.CUT))
        self.assertIsNotNone(self.sut.empty(im, a, 1), 'the first one is seen to stand there already')

    def test_a_film_without_an_outline_is_a_window_like_the_others(self):
        window, room, who, colour, side, _ = self.sut.stop(film('unknown'), self.about, 'v_x_1')
        self.assertEqual((room, who, colour, side), ('', '', self.deep.GOLD, 'R'))
        self.assertEqual(self.files(), ['v_x_1.jpg'])

    def test_the_last_film_keeps_its_people_for_the_stage(self):
        self.outline('first')
        self.assertEqual(self.sut.stop(film('first'), self.about, 'v_x_4', last=True)[1:3], ('', ''))

    # ---- the way

    def test_the_flight_goes_by_films_somebody_steps_out_of(self):
        for name in ('f11', 'f21', 'f31'):
            self.outline(name)
        way = self.sut.around('movie', film('first'), self.about)
        self.assertEqual(len(way), 12)
        self.assertEqual(len(set(way)), 12)
        self.assertNotIn(film('first'), way)
        self.assertTrue(all(self.sut.told(p, self.about)[2] for p in way[:10]), 'the ten that are known come first')
        self.assertEqual(self.sut.around('tvshow', '', self.about), [], 'films are not series')

    def test_all_of_them_are_there_before_it_sets_off(self):
        f = self.flight()
        self.assertTrue(f.first(film('first')))
        self.assertTrue(f.rest(self.way(), end=film('f55')))
        self.assertEqual({k for k in self.put if k[0] == 'v'}, {'v0', 'v1', 'v2', 'v3', 'v4'})
        self.assertEqual(len(set(f.seen)), 5, 'every film once')
        self.assertIn('f55', f.seen)
        self.assertEqual(self.put['e1'], 'R')
        f.clear()
        self.assertEqual(self.files(), [], 'and nothing is left of it')
        self.assertFalse(any(v for k, v in self.put.items() if k[0] in 'vbc'))

    def test_what_did_not_come_is_a_golden_thing(self):
        self.kodi.broken.update('f%d%d' % (r, i) for r in range(1, 6) for i in range(1, 8))
        f = self.flight()
        f.first(film('first'))
        self.assertFalse(f.rest(self.way(), end=film('f55')), 'without the film itself there is nowhere to fly to')
        f = self.flight()
        f.first(film('first'))
        f.rest(self.way())
        self.assertEqual({k for k in self.put if k[0] == 'v'}, {'v0', 'v1', 'v2', 'v3'})
        self.assertTrue(all(s.startswith('o_') for s in f.seen[1:]), f.seen)

    def test_a_slow_device_does_not_fly(self):
        f = self.flight()
        f.first(film('first'))
        f.took = [self.sut.SLOW + .1]
        self.assertFalse(f.rest(self.way(), end=film('f55')))

    def test_a_window_that_was_closed_is_not_waited_for(self):
        f = self.flight()
        f.first(film('first'))
        begun = time.monotonic()
        with mock.patch.object(self.sut, 'stop', side_effect=lambda *a, **k: time.sleep(.3) or self.fail('drawn')):
            self.assertFalse(f.rest(self.way(), gone=lambda: True))
        self.assertLess(time.monotonic() - begun, 1)
        self.assertTrue(f.over)

    def test_the_light_mode_and_a_weak_device_are_left_in_peace(self):
        self.assertFalse(self.sut.still())
        self.kodi.true.add('Skin.HasSetting(Onyx2LowMotion)')
        self.assertTrue(self.sut.still())
        self.kodi.true.clear()
        self.kodi.said['studio.eco'] = '1'
        self.assertTrue(self.sut.still(), 'nothing is known of its memory')
        del self.kodi.said['studio.eco']
        self.kodi.said['d.took'] = '0.90 1'
        self.assertTrue(self.sut.still(), 'it has turned out to be slow')
        self.assertFalse(self.sut.still(3), 'one slow film while the device was busy is not a verdict')
        self.kodi.said['d.took'] = '0.20 7'
        self.assertFalse(self.sut.still())

    def device(self, total='2976MB', free='1100MB', cores=4):
        """A small one: the home goes easy on it."""
        self.kodi.said['studio.eco'] = '1'
        self.kodi.tells.update({'System.Memory(total)': total, 'System.Memory(free)': free, 'System.AddonVersion(skin.povil.onyx)': '4.0.0'})
        patch = mock.patch.object(self.sut.os, 'sched_getaffinity', lambda pid: set(range(cores)), create=True)
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_small_device_that_is_quick_flies_too(self):
        self.device()
        self.assertFalse(self.sut.still())
        self.kodi.said['d.took'] = '0.44 1'
        self.assertFalse(self.sut.still())
        self.kodi.said['d.took'] = '0.46 1'
        self.assertTrue(self.sut.still(), 'a large one would still fly with this')
        del self.kodi.said['studio.eco']
        self.assertFalse(self.sut.still())

    def test_a_small_device_with_nothing_to_spare_does_not_fly(self):
        for k in (dict(total='1.5 GB'), dict(free='420MB'), dict(cores=2), dict(total='')):
            with self.subTest(**k):
                self.device(**k)
                self.assertTrue(self.sut.still())
        self.device()
        self.kodi.said['studio.throttle'] = '1'
        self.assertTrue(self.sut.still(), 'the home itself does not keep up')

    def test_nobody_waits_on_a_small_device_until_the_drawing_is_loaded(self):
        self.device()
        with mock.patch.object(self.sut, 'loaded', lambda: False):
            f = self.sut.begin(lambda **k: self.put.update(k), self.about, lambda t: None, 'movie', film('first'), 5)
            self.assertEqual((f.have, self.kodi.read, self.put), (set(), [], {}))
            self.assertFalse(f.rest(self.way(), end=film('f55')))
        with mock.patch.dict(self.sut.sys.modules):
            self.assertTrue(self.sut.loaded())
            self.sut.sys.modules.pop('PIL.Image')
            self.assertFalse(self.sut.loaded())
            del self.kodi.said['studio.eco']
            self.assertTrue(self.sut.loaded(), 'on a large one it takes no time')

    def test_nobody_waits_a_third_time_for_a_flight_that_is_never_ready(self):
        def try_one(slow):
            gate = threading.Event()
            self.addCleanup(gate.set)
            f = self.flight()
            f.first(film('first'))
            with mock.patch.object(self.sut, 'picture', lambda p: slow and self.deep.stem(p) == 'f55' and gate.wait(9) or self.picture(p)):
                return f.rest(self.way(), end=film('f55'), limit=.3 if slow else 8)
        said = []
        for slow in (True, False, True, True):
            said.append((try_one(slow), self.sut.still()))
        self.assertEqual(said, [(False, False), (True, False), (False, False), (False, True)])

    def fly(self, counted, over=lambda: False, seconds=3):
        """Four seconds in no time at all; counted: what Kodi says of its pictures at every moment."""
        now = [100.0]
        self.kodi.xbmc.getInfoLabel, before = lambda x: counted(now[0] - 100) if x == 'System.FPS' else self.kodi.label(x), self.kodi.xbmc.getInfoLabel
        with mock.patch.object(self.sut, 'time', types.SimpleNamespace(monotonic=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))):
            others = set(threading.enumerate())
            self.sut.watched(seconds, over)
            for t in set(threading.enumerate()) - others:
                t.join(5)
        self.kodi.xbmc.getInfoLabel = before

    def test_a_flight_that_was_no_pleasure_is_not_repeated(self):
        self.kodi.tells['System.AddonVersion(skin.povil.onyx)'] = '4.0.0'
        self.fly(lambda t: '59.94')
        self.fly(lambda t: '4.00' if t < 2 else '23.98')            # (the first number tells of the rest before it)
        self.fly(lambda t: '9.10', over=lambda: True)               # (skipped)
        self.fly(lambda t: '')
        self.kodi.said['inf.slow'] = '5'                            # (slow motion, for a film of it)
        self.fly(lambda t: '9.10')
        del self.kodi.said['inf.slow']
        self.assertEqual((self.kodi.done, self.sut.still()), ([], False))
        self.fly(lambda t: '59.94' if t < 2 else '9.10')
        self.assertEqual((self.kodi.done, self.sut.still()), (['Skin.SetString(DeepTired,4.0.0 1)'], True))

    def test_the_verdict_on_a_device_is_the_second_one_and_ends_with_the_version(self):
        self.kodi.tells.update({'System.AddonVersion(skin.povil.onyx)': '4.0.0', 'Skin.String(DeepTired)': '4.0.0 1'})
        self.assertFalse(self.sut.still(), 'Kodi was started anew: it gets one more chance')
        self.fly(lambda t: '9.10')
        self.assertEqual(self.kodi.done, ['Skin.SetString(DeepTired,4.0.0 2)'])
        del self.kodi.said['d.tired']
        self.kodi.tells['Skin.String(DeepTired)'] = '4.0.0 2'
        self.assertTrue(self.sut.still())
        self.kodi.tells['System.AddonVersion(skin.povil.onyx)'] = '4.0.1'
        self.assertFalse(self.sut.still())
        self.fly(lambda t: '9.10')
        self.assertEqual(self.kodi.done[1:], ['Skin.SetString(DeepTired,4.0.1 1)'])

    # ---- drawn ahead

    def ahead(self, button='9590', at=None):
        a = self.sut.Ahead(self.about)
        a.look(button, at or film('first'))
        for _ in range(500):
            if not a.busy:
                break
            time.sleep(.01)
        self.assertFalse(a.busy)
        return a

    def test_while_the_eye_rests_on_the_button_the_films_are_drawn(self):
        self.ahead()
        self.assertIn('v3', json.loads(self.kodi.said['d.fly'])['props'])
        self.kodi.read.clear()
        f = self.sut.begin(lambda **k: self.put.update(k), self.about, print, 'movie', film('first'), 5)
        self.assertEqual(f.have, {0, 1, 2, 3})
        self.assertEqual(self.kodi.read, [], 'nothing is drawn twice')
        self.assertNotIn('d.fly', self.kodi.said, 'and nobody else takes them')
        self.assertTrue(f.rest(self.way(), end=film('f55')))
        self.assertEqual(self.kodi.read, ['f55'])

    def test_only_a_button_that_opens_a_flight_asks_for_one(self):
        self.ahead('9600')
        self.assertNotIn('d.fly', self.kodi.said)
        a = self.ahead('8400')
        d = json.loads(self.kodi.said['d.fly'])
        self.assertEqual((d['kind'], d['n']), ('movie', self.sut.LONG[0]))
        self.kodi.read.clear()
        a.look('8400', film('first'))
        self.assertFalse(a.busy, 'once is enough while the eye stays there')
        self.kodi.said['d.took'] = '0.90 3'
        a.look('9590', film('first'))
        self.assertFalse(a.busy, 'a slow device has nothing to prepare')

    def test_a_film_that_is_just_being_drawn_is_waited_for(self):
        """The home has everything loaded that draws a film; the window that opens would have to load it first."""
        self.kodi.said['d.fly'] = 'soon'
        threading.Timer(.15, lambda: self.ahead()).start()
        f = self.sut.begin(lambda **k: self.put.update(k), self.about, print, 'movie', film('first'), 5)
        self.assertGreaterEqual(f.have, {0})
        self.assertEqual(self.kodi.read.count('first'), 1, 'drawn once')
        self.kodi.said['d.fly'] = 'soon'         # and when nothing comes of it the window draws its own
        begun = time.monotonic()
        f = self.sut.begin(lambda **k: self.put.update(k), self.about, print, 'movie', film('first'), 5)
        self.assertEqual(f.have, {0})
        self.assertLess(time.monotonic() - begun, 3)
        self.device()                           # a small one is slow enough in opening the window: half a second at most
        self.kodi.said['d.fly'] = 'soon'
        begun = time.monotonic()
        with mock.patch.object(self.sut, 'loaded', lambda: False):
            self.sut.begin(lambda **k: self.put.update(k), self.about, print, 'movie', film('first'), 5)
        self.assertLess(time.monotonic() - begun, .7)

    def test_nothing_is_promised_that_does_not_come(self):
        self.kodi.rows.clear()
        self.ahead()
        self.assertNotIn('d.fly', self.kodi.said)
        self.kodi.true.add('Skin.HasSetting(Onyx2LowMotion)')
        self.ahead()
        self.assertNotIn('d.fly', self.kodi.said)

    def test_what_was_drawn_for_another_flight_is_not_taken(self):
        for kind, at, n in (('tvshow', film('first'), 5), ('movie', film('f22'), 5), ('movie', film('first'), 6)):
            self.ahead()
            self.put.clear()
            f = self.sut.begin(lambda **k: self.put.update(k), self.about, print, kind, at, n)
            self.assertEqual(f.have, {0}, (kind, n))
            self.assertEqual(f.seen, [self.deep.stem(at)])

    def test_what_is_not_there_any_more_is_drawn_again(self):
        for spoil in (lambda: [f.unlink() for f in (self.kodi.temp / 'temp/onyx').glob('v_*_2_*_.jpg')], lambda: self.kodi.said.update({'d.fly': '{"kind": "movie"'}), lambda: self.kodi.said.update({'d.fly': '[1]'})):
            self.ahead()
            spoil()
            f = self.sut.begin(lambda **k: self.put.update(k), self.about, print, 'movie', film('first'), 5)
            self.assertEqual(f.have, {0})

    def test_the_drawing_ends_when_the_button_was_pressed(self):
        """Two threads that draw at once make each other wait: whoever sets off takes what there is."""
        real, gate = self.sut.stop, threading.Event()

        def slow(p, *a, **k):
            if self.kodi.read:
                gate.wait(5)
            return real(p, *a, **k)
        with mock.patch.object(self.sut, 'stop', slow):
            a = self.sut.Ahead(self.about)
            a.look('9590', film('first'))
            for _ in range(500):
                if self.kodi.said.get('d.fly', 'soon') != 'soon':
                    break
                time.sleep(.01)
            f = self.sut.begin(lambda **k: self.put.update(k), self.about, print, 'movie', film('first'), 5)
            self.assertEqual(f.have, {0})
            gate.set()
            for _ in range(500):
                if not a.busy:
                    break
                time.sleep(.01)
        self.assertTrue(a.flight.over)
        self.assertNotIn('d.fly', self.kodi.said)

    def settle(self, a, button, p):
        """The home's loop asks four times a second."""
        for _ in range(4):
            a.look(button, p)
            for _ in range(500):
                if not a.busy:
                    break
                time.sleep(.01)
        self.assertFalse(a.busy)

    def test_when_another_film_comes_to_the_screen_only_the_first_one_changes(self):
        a = self.ahead()
        self.assertEqual(len(self.kodi.read), 4)
        others = json.loads(self.kodi.said['d.fly'])['props']
        new = [film('f3%d' % i) for i in range(1, 8) if 'f3%d' % i not in self.kodi.read]
        self.kodi.read.clear()
        for p in new:
            self.settle(a, '9590', p)
        self.assertEqual(self.kodi.read, [self.deep.stem(p) for p in new], 'one picture for every film, not a whole flight')
        d = json.loads(self.kodi.said['d.fly'])
        self.assertEqual(d['at'], new[-1])
        self.assertNotEqual(d['props']['v0'], others['v0'])
        self.assertEqual(len([f for f in self.files() if f.split('_')[2] == '0']), 1, 'the pictures of the films before it are gone')
        self.assertEqual({k: v for k, v in d['props'].items() if k[1] != '0'}, {k: v for k, v in others.items() if k[1] != '0'})
        f = self.sut.begin(lambda **k: self.put.update(k), self.about, print, 'movie', new[-1], 5)
        self.assertEqual(f.have, {0, 1, 2, 3})
        self.assertTrue(f.rest(self.way(), end=film('f55')))

    def test_leaving_the_button_and_coming_back_costs_nothing(self):
        a = self.ahead()
        self.kodi.read.clear()
        for button in ('9600', '9590', '9702', '9590'):
            self.settle(a, button, film('first'))
        self.assertEqual(self.kodi.read, [])
        self.settle(a, '9591', film('first'))          # series: other films
        self.assertEqual(json.loads(self.kodi.said.get('d.fly', '{"kind": "none"}'))['kind'], 'none', 'this small home has no series')

    def test_the_eye_that_moves_on_ends_the_drawing(self):
        real, gate = self.sut.stop, threading.Event()

        def slow(p, *a, **k):
            if len(self.kodi.read) > 1:
                gate.wait(5)
            return real(p, *a, **k)
        with mock.patch.object(self.sut, 'stop', slow):
            a = self.sut.Ahead(self.about)
            a.look('9590', film('first'))
            while len(self.kodi.read) < 2:
                time.sleep(.01)
            a.look('9600', film('first'))
            self.assertTrue(a.flight.over)
            gate.set()
            for _ in range(500):
                if not a.busy:
                    break
                time.sleep(.01)
        self.assertFalse(a.busy)
        self.assertLess(len(a.flight.have), 4)

    def test_after_a_flight_the_next_one_is_drawn_when_the_device_has_had_a_rest(self):
        a = self.ahead()
        self.sut.begin(lambda **k: None, self.about, print, 'movie', film('first'), 5)
        self.kodi.read.clear()
        self.settle(a, '9590', film('first'))
        self.assertEqual(self.kodi.read, [], 'not while the window still opens')
        a.calm = 0
        self.settle(a, '9590', film('first'))
        self.assertEqual(json.loads(self.kodi.said['d.fly'])['at'], film('first'))

    def test_a_picture_that_was_stuck_does_not_bring_back_a_flight_that_was_used(self):
        real, gate, stuck = self.sut.stop, threading.Event(), threading.Event()
        self.addCleanup(gate.set)

        def slow(p, about, name, *a, **k):
            if '_3_' in name[6:] and not stuck.is_set():
                stuck.set()
                gate.wait(6)
            return real(p, about, name, *a, **k)
        with mock.patch.object(self.sut, 'stop', slow):
            a = self.sut.Ahead(self.about)
            a.look('9590', film('first'))
            self.assertTrue(stuck.wait(5))
            while len(a.flight.have) < 3:
                time.sleep(.01)
            a.look('9600', film('first'))                    # the eye moves on, and comes back when another film is there
            self.settle(a, '9590', film('f37'))
            self.sut.begin(lambda **k: None, self.about, print, 'movie', film('f37'), 5)
            used = a.flight
            a.look('9590', film('f37'))
            self.assertIsNone(a.flight)
            gate.set()
            time.sleep(.8)
        self.assertNotIn('d.fly', self.kodi.said)
        used.over = False
        used.put(v3='whatever.jpg')                      # not even in the very moment in which it was used
        self.assertNotIn('d.fly', self.kodi.said)
        a.calm = 0
        self.settle(a, '9590', film('f36'))
        self.assertEqual(json.loads(self.kodi.said['d.fly'])['at'], film('f36'), 'and the next one is drawn as always')

    def test_a_flight_that_cannot_be_drawn_is_not_tried_again_and_again(self):
        self.kodi.broken.add('first')
        with mock.patch.object(self.sut, 'GOLDEN', []):
            a = self.ahead()
            self.settle(a, '9590', film('first'))
        self.assertLessEqual(self.kodi.read.count('first'), 1)
        self.assertNotIn('d.fly', self.kodi.said)

    def test_what_comes_too_late_never_takes_the_place_of_what_hangs_there(self):
        """A slow picture is given up and a golden thing hangs in its place; when the slow one arrives after all, nobody sees it."""
        gate, real = threading.Event(), self.kodi.read

        def slow(p):
            if self.deep.stem(p).startswith('f'):
                gate.wait(5)
            return self.picture(p)
        with mock.patch.object(self.sut, 'picture', slow):
            f = self.flight()
            f.first(film('first'))
            self.assertTrue(f.rest(self.way(), end='special://skin/media/povil/deep/o_moon.jpg', limit=.3))
            shown = {k: Path(self.kodi.path(v)) for k, v in self.put.items() if k[0] == 'v'}
            before = {k: p.read_bytes() for k, p in shown.items()}
            files = set(self.files())
            gate.set()
            time.sleep(1.2)
            self.assertEqual({k: p.read_bytes() for k, p in shown.items()}, before)
            self.assertEqual(set(self.files()), files, 'and it leaves nothing behind')

    # ---- the evening window

    def test_a_landing_that_is_long_in_coming_is_not_waited_for(self):
        gate = threading.Event()
        self.addCleanup(gate.set)

        def slow(p):
            if self.deep.stem(p) == 'f55':
                gate.wait(20)
            return self.picture(p)
        with mock.patch.object(self.sut, 'picture', slow):
            s, told, steps = self.search(SHORT=(5, 30))
            s.found(film('f55'))
            s.begin()
            self.off(told)
            time.sleep(.1)
            begun = time.monotonic()
            self.assertTrue(s.skip(7), 'the key ends the flight')
            self.wait(s, 2)
            self.assertLess(time.monotonic() - begun, .3, 'at once')
            s, told, steps = self.search(SHORT=(5, .4))
            s.found(film('f55'))
            s.begin()
            self.wait(s, 4)
        self.assertEqual(s.flight.seen[-1], 'o_moon', 'the golden moon is there in its place')

    def search(self, prepared=True, **quick):
        for name, value in dict(dict(PAUSE=.3, TURN=.2, SHORT=(5, .4)), **quick).items():
            patch = mock.patch.object(self.sut, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        told = {}
        s = self.sut.Search(types.SimpleNamespace(setProperty=lambda k, v: told.update({k: v}) or steps.append((k, v))), 'movie') if [steps := []] else None
        self.addCleanup(s.end)
        return s, told, steps

    def off(self, told, secs=8):
        until = time.monotonic() + secs
        while not told.get('roll'):
            self.assertLess(time.monotonic(), until, 'it never set off')
            time.sleep(.01)

    def wait(self, s, secs=6):
        until = time.monotonic() + secs
        while s.on and time.monotonic() < until:
            time.sleep(.01)
        self.assertFalse(s.on, 'it has come to an end')

    def test_it_lands_on_the_first_film_that_was_found(self):
        s, told, steps = self.search()
        self.assertEqual(told['fly'], '1')
        s.found(film('f55'))
        s.found(film('f44'))
        s.begin()
        self.wait(s)
        self.assertIn('f55', self.kodi.read)
        self.assertNotIn('f44', s.flight.seen[4:])
        self.assertIn(('flew', '1'), steps)
        self.assertLess([k for k, v in steps].index('v3'), [k for k, v in steps].index('roll'), 'all the films hang there before it sets off')

    def test_it_may_be_found_while_the_camera_is_on_its_way(self):
        s, told, steps = self.search(PAUSE=.05, TURN=3)
        s.begin()
        self.off(told)
        s.found(film('f55'))
        self.wait(s)
        self.assertEqual(s.flight.seen[-1], 'f55')

    def test_when_nothing_was_found_the_moon_is_there(self):
        s, told, steps = self.search()
        s.begin()
        self.wait(s)
        self.assertEqual(s.flight.seen[-1], 'o_moon')

    def test_a_key_ends_it_and_does_nothing_else(self):
        s, told, steps = self.search(SHORT=(5, 30))
        s.begin()
        self.off(told)
        for back in (9, 10, 92, 216):
            self.assertFalse(s.skip(back), 'the way back is the window\'s own')
        self.assertTrue(s.skip(107))
        self.assertTrue(s.on, 'a mouse that moved has not asked for anything')
        self.assertTrue(s.skip(7))
        self.wait(s, 2)
        self.assertTrue(s.skip(7), 'the same press once more')
        time.sleep(.35)
        self.assertFalse(s.skip(7))

    def test_a_window_that_is_gone_does_not_keep_it(self):
        s, told, steps = self.search(SHORT=(5, 30))
        s.window = types.SimpleNamespace(setProperty=mock.Mock(side_effect=RuntimeError('deleted')))
        s.begin()
        self.wait(s, 3)

    def test_whatever_happens_to_the_flight_what_was_chosen_is_shown(self):
        """"Surprise me": the window that shows what was chosen never waits for a flight that broke down."""
        steps = []
        window = type('WindowXMLDialog', (), {'setFocusId': lambda s, i: None, 'close': lambda s: None, 'setProperty': lambda s, k, v: steps.append((k, v))})
        core = types.SimpleNamespace(p=lambda k: '', store=self.kodi.temp, mon=types.SimpleNamespace(abortRequested=lambda: False))
        self.kodi.xbmc.sleep = lambda n: None
        m = script('inf62', xbmc=self.kodi.xbmc, xbmcvfs=mock.MagicMock(), deep62=self.deep, dive62=self.sut, xbmcgui=types.SimpleNamespace(Window=self.kodi.gui.Window, WindowXMLDialog=window, WindowXML=window),
                   ask62=types.ModuleType('ask62'), living60=types.SimpleNamespace(u=core, get=lambda k: '', vis=lambda c: True, Verdict=object))
        chosen = dict(num=5, kind='movie', bg=film('f55'))
        for broken, rolled in ((False, True), (True, False)):
            with self.subTest(broken=broken), mock.patch.multiple(m, soon=lambda p: None, warm=lambda p: None), mock.patch.object(self.sut, 'LONG', (5, .2)):
                steps.clear()
                d = m.Dive()
                d.setup('movie', [dict(num=n, bg=film('f1%d' % n)) for n in range(1, 8)])
                d.facts = lambda d: dict(title='a name')
                d.turn, d.used = 1, set()
                with mock.patch.object(d.flight, 'rest', side_effect=TypeError('broken')) if broken else contextlib.nullcontext():
                    d.fall(1, chosen)
                told = dict(steps)
                self.assertEqual((told.get('done'), told.get('title'), told.get('now')), ('1', 'a name', film('f55')))
                self.assertIs(d.last, chosen)
                self.assertEqual((('roll', '1') in steps, told.get('roll')), (rolled, ''))

    def test_on_a_weak_device_the_window_opens_without_it(self):
        self.kodi.said['studio.eco'] = '1'
        s, told, steps = self.search()
        self.assertFalse(s.on)
        self.assertEqual((told, self.kodi.read), ({}, []))
        s.begin()
        self.assertFalse(s.skip(7))


class Windows(unittest.TestCase):
    """The camera is nothing but the movements in these windows; dive62.py only knows how long it is under way."""
    @classmethod
    def setUpClass(cls):
        source = (SKIN / 'scripts/dive62.py').read_text(encoding='utf-8')
        said = lambda name: re.search(r'^%s = (.*?)(?:\s+#.*)?$' % name, source, re.M)[1]
        cls.long, cls.short = eval(re.search(r'^LONG, SHORT = (.*?)\s+#', source, re.M)[1])
        cls.turn = float(said('TURN'))
        cls.flights = {}
        for name, (n, secs) in (('InfDive', cls.long), ('OnyxTonight23', cls.short)):
            root = ET.parse(WINDOWS / (name + '.xml')).getroot()
            whole = next(c for c in root.iter('control') if c.get('description') == 'the flight')
            cls.flights[name] = whole, [next(c for c in whole.iter('control') if c.get('description') == 'film %d' % k) for k in range(n)], secs

    def steps(self, control):
        """side -> the zooms of the camera's step, in the order in which they come."""
        out = {}
        for a in control.findall('animation'):
            zooms = [e for e in a.findall('effect') if e.get('type') == 'zoom']
            if a.get('type') == 'Conditional' and 'roll' in (a.get('condition') or '') and zooms:
                out[re.search(r'\(e\d+\),([RL])\)', a.get('condition'))[1]] = zooms
        return out

    def test_every_film_hangs_in_the_one_before_it(self):
        for name, (whole, films, secs) in self.flights.items():
            for before, after in zip(films, films[1:]):
                self.assertIn(after, list(before.iter('control')), name)
            self.assertFalse(any(c.get('description') == 'film %d' % len(films) for c in whole.iter('control')), 'one film more than dive62.py draws')

    def test_a_film_fills_the_window_when_the_camera_is_there(self):
        """It is drawn a quarter as large round one point, and the camera comes four times nearer round the same point: then it stands where the film before it stood."""
        for name, (whole, films, secs) in self.flights.items():
            for before, after in zip(films, films[1:]):
                small = {re.search(r',([RL])\)', a.get('condition'))[1]: a for a in after.findall('animation') if a.get('effect') == 'zoom'}
                steps = self.steps(before)
                self.assertEqual(sorted(steps), ['L', 'R'])
                for side, zooms in steps.items():
                    self.assertEqual({z.get('center') for z in zooms}, {small[side].get('center')}, (name, before.get('description'), side))
                    grown = 1.
                    for z in zooms:
                        self.assertEqual(z.get('start'), '100')
                        grown *= float(z.get('end')) / 100
                    self.assertAlmostEqual(grown * float(small[side].get('end')) / 100, 1, 2)
                    self.assertIn('e%s)' % before.get('description')[-1], small[side].get('condition'), 'it hangs on the side where there is room')

    def test_the_script_and_the_windows_agree_about_the_time(self):
        for name, (whole, films, secs) in self.flights.items():
            times = []
            for f in films[:-1]:
                for zooms in self.steps(f).values():
                    self.assertEqual(len({(z.get('delay'), z.get('time')) for z in zooms}), 1)
                times.append((int(zooms[0].get('delay')), int(zooms[0].get('time'))))
            for (t, long), (after, _) in zip(times, times[1:]):
                self.assertEqual(t + long, after, 'one step after the other')
            self.assertAlmostEqual(sum(times[-1]) / 1000., secs, 3, name)
        self.assertLess(times[-2][0] / 1000., self.turn, 'the short one looks for what was found as long as it can')
        self.assertLess(self.turn, times[-1][0] / 1000., 'and has it before the camera turns to it')

    def test_a_small_device_flies_without_the_rays(self):
        """Two layers over the whole screen that nobody misses there."""
        for name, (whole, films, secs) in self.flights.items():
            rays = [c for c in whole.iter('control') if (c.findtext('texture') or '').endswith('warp.png')]
            self.assertEqual(len(rays), 2, name)
            for c in rays:
                self.assertIn('String.IsEmpty(Window(home).Property(studio.eco))', c.findtext('visible'), name)
            for c in films:
                self.assertNotIn('studio.eco', ''.join(v.text for v in c.iter('visible')) + ''.join(a.get('condition') or '' for a in c.iter('animation')), 'the films themselves are the same everywhere')

    def test_it_lands_under_the_words_side_of_the_real_stage(self):
        """The flight is over when the stage has taken its place: from then on nothing of it is seen."""
        for name, (whole, films, secs) in self.flights.items():
            self.assertRegex(' + '.join(v.text for v in whole.findall('visible')), r'!\S*String\.IsEmpty|\+ !')
            last = films[-1]
            self.assertFalse(self.steps(last), 'the last one is where it ends')

    def test_the_buttons_that_open_it_are_the_ones_it_is_drawn_ahead_for(self):
        source = (SKIN / 'scripts/deep62.py').read_text(encoding='utf-8')
        doors = eval(re.search(r'^DOORS = (\{.*?\})', source, re.M)[1])
        home = {c.get('id'): c for c in ET.parse(SKIN / 'xml/Home.xml').getroot().iter('control') if c.get('id') in doors}
        self.assertEqual(set(home), set(doors))
        for button, (kind, short) in doors.items():
            opens = [e.text for e in home[button].findall('onclick') if e.text and 'RunScript' in e.text]
            self.assertTrue(any(('tonight,%s' if short else 'dive,%s') % kind in t for t in opens), (button, opens))


class OtherPictures(unittest.TestCase):
    """The suggestions come with the picture TMDb shows today; the skin may know another picture of the same film."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.films = Path(folder.name)
        parts = dict(xbmc=mock.MagicMock(), xbmcgui=mock.MagicMock(), xbmcvfs=types.SimpleNamespace(translatePath=lambda p: str(self.films) + '/'))
        self.deep = script('deep62', ask62=types.ModuleType('ask62'), later62=types.SimpleNamespace(LINE=re.compile('.'), Later=None, picture=None), **parts)
        self.write({'aaa': 'R01A1B2C30-', 'bbb': 'R00A1B2C30-', 'ccc': 'L01A1B2C30-'}, ['m7', 'm8', 't7'])

    def write(self, about, of):
        (self.films / 'index.json').write_text(json.dumps(about), encoding='utf-8')
        (self.films / 'ids.json').write_text(json.dumps(of), encoding='utf-8')

    def got(self, kind, num, name):
        return self.deep.better([dict(kind=kind, num=num, bg='https://image.tmdb.org/t/p/w780/%s.jpg' % name)])[0]['bg']

    def test_the_picture_somebody_steps_out_of_is_taken(self):
        large = 'https://image.tmdb.org/t/p/w1280/%s.jpg'
        self.assertEqual(self.got('movie', 7, 'new'), large % 'aaa')
        self.assertEqual(self.got('tvshow', 7, 'new'), large % 'ccc', 'a series with the number of a film')
        self.assertEqual(self.got('movie', 7, 'aaa'), large % 'aaa')
        self.assertEqual(self.got('movie', 8, 'new'), large % 'new', 'nobody steps out of the other one either')
        self.assertEqual(self.got('movie', 9, 'new'), large % 'new', 'a film the skin does not know')

    def test_nothing_else_is_touched(self):
        items = [dict(kind='movie', num=7, bg=''), dict(kind='movie', num=7), dict(kind='movie', num=7, bg='http://elsewhere/w780/x.jpg'), dict(num=None, bg=None)]
        self.assertEqual(self.deep.better([dict(i) for i in items]), items)
        for spoiled in ('', '{', '[]', '{"aaa": 5}'):
            (self.films / 'index.json').write_text(spoiled, encoding='utf-8')
            self.assertIn('new', self.got('movie', 7, 'new'))

    def test_the_numbers_that_ship_belong_to_the_films_that_ship(self):
        films = SKIN / 'media/povil/deep/films'
        about, of = (json.loads((films / (n + '.json')).read_text(encoding='utf-8')) for n in ('index', 'ids'))
        self.assertEqual(len(about), len(of))
        self.assertTrue(all(re.fullmatch(r'(?:[mt]\d+)?', x) for x in of))
        self.assertGreater(sum(map(bool, of)), len(of) * .8)


class Asking(unittest.TestCase):
    """Kodi 21 keeps everything it was ever asked in one list, and moves that list without a lock while the screen reads it: a script
    that asked for something new brought it down (6 of 8 runs of a script that did nothing else; none of 7 the way of ask62.py)."""
    def setUp(self):
        self.kodi = []
        self.xbmc = types.SimpleNamespace(getInfoLabel=lambda t: self.kodi.append(('read', t)) or 'x', getCondVisibility=lambda c: self.kodi.append(('named', c)) or False,
                                          executebuiltin=lambda what, *wait: self.kodi.append(('done', what) + wait))
        self.sut = script('ask62', xbmc=self.xbmc)
        files = mock.patch.dict(sys.modules, xbmcvfs=types.SimpleNamespace(exists=lambda path: False))       # (not the app: nobody ends the program that runs the tests)
        files.start()
        self.addCleanup(files.stop)

    def test_what_is_new_is_named_in_a_condition_first(self):
        self.assertIs(self.xbmc.getInfoLabel, self.sut.info, 'whoever asks Kodi from now on asks this way')
        self.assertEqual(self.xbmc.getInfoLabel('ListItem.Title'), 'x')
        self.assertEqual(self.kodi, [('named', 'String.IsEmpty(ListItem.Title)'), ('read', 'ListItem.Title')])
        self.kodi.clear()
        self.xbmc.getInfoLabel('ListItem.Title')
        self.assertEqual(self.kodi, [('read', 'ListItem.Title')], 'once is enough: Kodi knows it now')

    def test_every_part_of_a_longer_question_is_named(self):
        text = 'a $INFO[Container(5).ListItem(1).Label,(,)] $INFO[Window(home).Property(d.for)] $ESCINFO[ListItem.Plot]'
        self.xbmc.getInfoLabel(text)
        self.assertEqual(self.kodi[0], ('named', ' | '.join('String.IsEmpty(%s)' % x for x in ('Container(5).ListItem(1).Label', 'Window(home).Property(d.for)', 'ListItem.Plot'))))
        self.assertEqual(self.kodi[1], ('read', text))

    def test_a_command_is_waited_for_without_the_lock(self):
        """xbmc.executebuiltin(x, True) holds the lock of all of Kodi's Python while Kodi's own thread is busy; if that one is just stopping an add-on, both wait for ever."""
        said, turns = {}, []

        class Monitor:
            def waitForAbort(this, seconds):          # (Kodi has its turn only here)
                turns.append(seconds)
                if len(turns) == 3:
                    said.update((what[12:].split(',')[0], '1') for _, what in self.kodi if what.startswith('SetProperty('))
                return len(turns) > 50
        window = types.SimpleNamespace(getProperty=lambda k: said.get(k, ''), clearProperty=lambda k: said.pop(k, None))
        self.xbmc.Monitor = Monitor
        with mock.patch.dict(sys.modules, xbmcgui=types.SimpleNamespace(Window=lambda n: window)):
            self.xbmc.executebuiltin('Skin.Reset(Sleep5)', True)
        self.assertEqual([k[:2] for k in self.kodi], [('done', 'Skin.Reset(Sleep5)'), ('done', self.kodi[1][1])], 'and never with a second word')
        self.assertTrue(self.kodi[1][1].startswith('SetProperty(povil.done.ask.'))
        self.assertEqual((len(turns), said), (3, {}), 'it goes on when Kodi has done it, and leaves nothing behind')
        self.kodi.clear()
        self.xbmc.executebuiltin('Dialog.Close(all)')
        self.assertEqual((self.kodi, len(turns)), ([('done', 'Dialog.Close(all)')], 3), 'nobody waits who did not ask to')

    def test_everybody_hears_that_kodi_closes(self):
        """Kodi 21 says "abortRequested" to the scripts of an add-on only. The skin's own were waited for, five seconds each, and killed."""
        waits, told = [], []

        class Strict(type):
            """Kodi 22: nobody changes one of its classes, or one made of it, once it is there."""
            def __setattr__(cls, name, value):
                raise AttributeError("cannot modify read-only attribute '%s'" % name)

        class Monitor(metaclass=Strict):                    # (what it hears is as in Kodi 21, for a script of the skin)
            def waitForAbort(this, timeout=-1):
                waits.append(round(timeout, 3))
                for method in told[:len(waits) // 3]:       # (the word comes while somebody waits)
                    this.onNotification('xbmc', method, '{}')
                return False

            def abortRequested(this):
                return False

            def onNotification(this, sender, method, data):
                pass
        kodi = types.SimpleNamespace(**dict(vars(self.xbmc), Monitor=Monitor))
        script('ask62', xbmc=kodi)
        first, other = kodi.Monitor(), kodi.Monitor()
        self.assertFalse(first.waitForAbort(.25))
        self.assertEqual(waits, [.1, .1, .05], 'as long as it was asked to, and never longer in one piece')
        self.assertFalse(first.abortRequested() or other.abortRequested())
        waits.clear(), told.extend(['Player.OnStop', 'System.OnQuit'])
        self.assertTrue(first.waitForAbort(7))
        self.assertEqual(len(waits), 6, 'not to the end of the seven seconds')
        self.assertTrue(other.abortRequested(), 'one hears it, all of them know it')
        waits.clear()
        self.assertTrue(other.waitForAbort(3) and other.waitForAbort())
        self.assertEqual(waits, [])

    def test_who_began_after_the_word_asks_once(self):
        """Closed thirteen seconds after it was opened on a slow box: the second living script was started just before that word and read after it. Kodi's main thread answers nobody any more by then."""
        for answer, over in (('{"id":1,"jsonrpc":"2.0","result":null}', True), ('{"id":1,"jsonrpc":"2.0","result":{"true":true}}', False),
                             ('{"id":1,"jsonrpc":"2.0","error":{"code":-32601}}', False), (None, False)):
            with self.subTest(answer):
                asked, waits = [], []

                class Monitor:
                    def waitForAbort(this, timeout=-1):
                        waits.append(timeout)
                        return False

                    def abortRequested(this):
                        return False
                kodi = types.SimpleNamespace(**dict(vars(self.xbmc), Monitor=Monitor, executeJSONRPC=lambda text: asked.append(text) or answer))
                script('ask62', xbmc=kodi)
                mine, other = kodi.Monitor(), kodi.Monitor()
                self.assertFalse(mine.abortRequested())
                self.assertEqual(asked, [], 'not before the script has time: a Kodi that is busy answers late')
                self.assertIs(mine.waitForAbort(.1), over)
                self.assertEqual(waits, [] if over else [.1])
                self.assertIs(other.abortRequested(), over, 'all of them know it')
                other.waitForAbort(.1)
                self.assertEqual(len(asked), 1)

    def test_kodi_22_says_it_itself(self):
        class Monitor:
            closes = False

            def waitForAbort(this, timeout=-1):
                return Monitor.closes

            def abortRequested(this):
                return Monitor.closes
        kodi = types.SimpleNamespace(**dict(vars(self.xbmc), Monitor=Monitor))
        script('ask62', xbmc=kodi)
        mine = kodi.Monitor()
        self.assertFalse(mine.waitForAbort(.2) or mine.abortRequested())
        Monitor.closes = True
        self.assertTrue(mine.waitForAbort(.2) and mine.waitForAbort() and mine.abortRequested())

    def test_a_monitor_that_is_made_after_the_word_learns_it_from_the_others(self):
        """28 Dec 2026, Kodi 22 on a slow box: the awake script heard the word and waited for its second living script, which had been read meanwhile and made its own monitor
        a moment too late. Nobody told that one, and Kodi stood there for more than forty seconds."""
        class Monitor:                                      # (as deaf as Kodi's: only who is there when the word comes hears it)
            there = []

            def __init__(this):
                this.heard = False
                Monitor.there.append(this)

            def waitForAbort(this, timeout=-1):
                return this.heard

            def abortRequested(this):
                return this.heard
        for how in ('abortRequested', 'waitForAbort'):
            with self.subTest(how):
                kodi = types.SimpleNamespace(**dict(vars(self.xbmc), Monitor=Monitor))
                script('ask62', xbmc=kodi).late.append(False)       # (the awake script asks Kodi nothing)
                first = kodi.Monitor()
                for each in Monitor.there:
                    each.heard = True
                second = kodi.Monitor()
                self.assertTrue(getattr(first, how)())
                self.assertTrue(second.abortRequested() and second.waitForAbort(5) and kodi.Monitor().waitForAbort())
                self.assertFalse(second.heard, 'Kodi never told it')

    def test_in_the_app_kodis_end_is_made_sure_of(self):
        """Kodi 22 waits for all of its own jobs before it goes, and one of them (the weather) waited for Kodi: two closings of eighteen in the first seconds never ended."""
        null, alive = '{"id":1,"jsonrpc":"2.0","result":null}', '{"id":1,"jsonrpc":"2.0","result":{"true":true}}'
        for app, how, answer, sure, questions in ((True, 'quit', alive, 1, 0), (True, 'flag', null, 1, 1), (True, 'flag', alive, 0, 1), (True, 'late', null, 1, 1), (True, 'late', alive, 0, 1),
                                                  (False, 'quit', alive, 0, 0), (False, 'flag', null, 0, 0), (False, 'late', null, 0, 1), (mock.MagicMock(), 'quit', alive, 0, 0)):
            with self.subTest(app=app, how=how, answer=answer):
                asked, sures, files = [], [], []

                class Monitor:
                    def waitForAbort(this, timeout=-1):
                        if how == 'quit':
                            this.onNotification('xbmc', 'System.OnQuit', '{}')
                        return how == 'flag'

                    def abortRequested(this):
                        return how == 'flag'

                    def onNotification(this, sender, method, data):
                        pass
                kodi = types.SimpleNamespace(**dict(vars(self.xbmc), Monitor=Monitor, executeJSONRPC=lambda text: asked.append(text) or answer))
                sut = script('ask62', xbmc=kodi)
                sut.close_for_sure = lambda: sures.append(1)
                if how != 'late':
                    sut.late.append(False)
                with mock.patch.dict(sys.modules, xbmcvfs=types.SimpleNamespace(exists=lambda path: files.append(path) or app)):
                    for _ in range(3):
                        kodi.Monitor().waitForAbort(.1)
                        kodi.Monitor().abortRequested()
                self.assertEqual((len(sures), len(asked)), (sure, questions), 'once, and after System.OnQuit Kodi is not asked: it would answer when it has closed')
                self.assertEqual(files, [] if how == 'late' and answer == alive else ['special://xbmc/system/povil-inside.json'])

    def test_two_threads_that_hear_it_in_the_same_moment(self):
        """Each saw that somebody else had heard it as well, and nobody made sure of the end."""
        for word in ('System.OnQuit', 'closing'):
            sut, sures, both = script('ask62', xbmc=self.xbmc), [], threading.Barrier(2)
            sut.close_for_sure = lambda: sures.append(1)

            class Told(list):
                def append(this, one):
                    list.append(this, one)
                    both.wait(5)
            sut.told = Told()
            with mock.patch.dict(sys.modules, xbmcvfs=types.SimpleNamespace(exists=lambda path: True)):
                threads = [threading.Thread(target=sut.heard, args=(word,)) for _ in range(2)]
                [t.start() for t in threads]
                [t.join(5) for t in threads]
            self.assertEqual((len(sut.told), sures), (2, [1]))

    def test_a_word_that_is_heard_only_while_it_waits(self):
        class Monitor:
            def waitForAbort(this, timeout=-1):
                return True

            def abortRequested(this):
                return False
        kodi = types.SimpleNamespace(**dict(vars(self.xbmc), Monitor=Monitor))
        script('ask62', xbmc=kodi)
        first, other = kodi.Monitor(), kodi.Monitor()
        self.assertFalse(first.abortRequested() or other.abortRequested())
        self.assertTrue(first.waitForAbort(.1))
        self.assertTrue(first.abortRequested() and other.abortRequested() and other.waitForAbort(5), 'one hears it, all of them know it')

    def test_whoever_waits_goes_by_it(self):
        waits = []
        for look, folder in [('living', SKIN)] + [(n, opened(n)) for n in LOOKS]:
            for path in sorted(folder.glob('scripts/*.py')):
                tree = ast.parse(path.read_bytes())
                if not any(isinstance(n, ast.Call) and getattr(n.func, 'id', getattr(n.func, 'attr', '')) in ('call', 'executebuiltin') and len(n.args) > 1 for n in ast.walk(tree)):
                    continue
                first = next(i for i, n in enumerate(tree.body) if isinstance(n, ast.Import) and any(a.name == 'ask62' for a in n.names))
                self.assertFalse([n for n in tree.body[:first] if 'executebuiltin' in ast.unparse(n)], '%s: %s keeps the old command' % (look, path.name))
                waits.append(path.name)
        self.assertLessEqual({'more5.py', 'night5.py', 'stuck5.py'}, set(waits))

    def test_an_empty_question_names_nothing(self):
        self.xbmc.getInfoLabel('')
        self.xbmc.getInfoLabel('only words $LOCALIZE[13]')
        self.assertEqual([k for k, _ in self.kodi], ['read', 'read'])

    def starts(self, path, done):
        """A script from its first line on, with everything it loads from beside it, in the order in which Python does it:
        'ask62' when that is loaded before anything could be read, and the name of the file when something is read before it."""
        for line in path.read_text(encoding='utf-8').split('\n'):
            for part in line.split(';') if line[:1].strip() else ():
                part = part.strip()
                found = re.match(r'from (\w+) import|import (.+?)(?:\s+#.*)?$', part)
                for name in ([found[1]] if found[1] else [n.split(' as ')[0].strip() for n in found[2].split(',')]) if found else ():
                    if name == 'ask62':
                        return name
                    beside = path.parent / (name + '.py')
                    if beside.exists() and beside not in done:
                        done.append(beside)
                        told = self.starts(beside, done)
                        if told:
                            return told
                if not found and 'getInfoLabel' in part and not part.startswith(('def ', '#', '"""')):
                    return path.stem
        return None

    def test_every_script_that_reads_something_asks_this_way(self):
        """The scripts Kodi starts by itself: in this look, and in the two that wait packed beside it."""
        checked = set()
        for look, folder in [('living', SKIN)] + [(n, opened(n)) for n in LOOKS]:
            names = set()
            for path in list(folder.rglob('*.xml')) + list(folder.rglob('*.py')):
                names |= set(re.findall(r'special://skin/scripts/(\w+)\.py', path.read_text(encoding='utf-8', errors='replace')))
            self.assertIn('onyx21', names)
            for name in sorted(names):
                path = folder / 'scripts' / (name + '.py')
                if not path.exists():       # (an older look keeps only the files that differ)
                    continue
                told, reads, seen, todo = self.starts(path, []), [], {path}, [path]
                while todo:                 # and all it may load later on
                    t = todo.pop()
                    source = t.read_text(encoding='utf-8')
                    if re.search(r'getInfoLabel|importlib|sys\.path\.insert', source):
                        reads.append(t.name)
                    for n in re.findall(r'(?:from|import|,) *(\w+)|__import__\(.(\w+)', source):
                        q = path.parent / ((n[0] or n[1]) + '.py')
                        if q.exists() and q not in seen and q.stem != 'ask62':
                            seen.add(q)
                            todo.append(q)
                if reads:
                    self.assertEqual(told, 'ask62', '%s: %s reads something from Kodi (%s)' % (look, name, ', '.join(reads)))
                    checked.add((look, name))
        self.assertGreaterEqual({n for look, n in checked if look == 'living'}, {'onyx21', 'deep62', 'inf61', 'inf62', 'look60', 'hello5', 'five5', 'more5', 'now5', 'night5', 'stuck5', 'living60', 'onyx_tools', 'povil_menu_editor', 'povil_trailers'})
        self.assertGreaterEqual(checked, {('onyx3', 'onyx21'), ('classic', 'onyx21')})


if __name__ == '__main__':
    unittest.main()
