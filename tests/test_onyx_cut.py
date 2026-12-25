"""How a film nobody has met before gets its character (skin.povil.onyx/scripts/later62.py and cut62.py): from the shelf when
it was cut once already, from the service otherwise, and the film simply stays in its window when neither answers. Every test
runs the real functions against a small server on this machine; nothing here leaves it.
"""
import importlib.util
import io
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import threading
import time
import types
import unittest
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / 'skin.povil.onyx/scripts'
LINE = 'L01A0B0C04-'
WAY = r'^[LR][012][01][0-9A-F]{6}[0-9a-f][LR-]$'
SIZE = (1280, 720)


def setUpModule():
    """The skin's scripts with a stand-in for the picture Kodi has loaded, and the pictures the tests use."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        raise unittest.SkipTest('Pillow (tests/requirements.txt)')
    g = globals()
    g.update(Image=Image, ImageDraw=ImageDraw, READ=[])

    class File:
        def __init__(self, path):
            READ.append(path)

        def readBytes(self):
            return bytearray(FILM)

        def close(self):
            pass
    g['patches'] = [mock.patch.object(sys, 'dont_write_bytecode', True), mock.patch.object(sys, 'path', [str(SCRIPTS)] + sys.path),
                    mock.patch.dict(sys.modules, xbmcvfs=types.SimpleNamespace(File=File))]
    for patch in patches:
        patch.start()
    for name in ('cut62', 'later62'):
        spec = importlib.util.spec_from_file_location(name, SCRIPTS / (name + '.py'))
        g[name] = importlib.util.module_from_spec(spec)
        sys.modules[name] = g[name]
        spec.loader.exec_module(g[name])
    g['FILM'], g['CUT'] = png(photo(), 'JPEG'), png(outline(standing))
    g['ON_SHELF'] = later62.packed(LINE, png(Image.new('LA', (960, 540), (255, 90))), png(Image.new('LA', (160, 90), (255, 60))))


def tearDownModule():
    for patch in reversed(globals().get('patches', [])):
        patch.stop()
    for name in ('cut62', 'later62'):
        sys.modules.pop(name, None)


def photo():
    """Somebody on the left third of a blue picture."""
    im = Image.new('RGB', SIZE, (30, 60, 120))
    d = ImageDraw.Draw(im)
    for x in range(-200, 1280, 40):
        d.line((x, 0, x + 200, 720), fill=(50, 90, 160), width=6)
    d.ellipse((260, 60, 460, 300), fill=(220, 170, 140))
    d.rounded_rectangle((180, 290, 540, 720), 60, fill=(150, 30, 30))
    return im


def standing(d):
    d.ellipse((260, 60, 460, 300), fill=255)
    d.rounded_rectangle((180, 290, 540, 720), 60, fill=255)


def lying(d):
    d.rectangle((200, 400, 600, 720), fill=255)


def outline(who):
    alpha = Image.new('L', SIZE, 0)
    who(ImageDraw.Draw(alpha))
    return Image.merge('LA', (Image.new('L', SIZE, 255), alpha))


def png(im, kind='PNG'):
    out = io.BytesIO()
    im.save(out, kind)
    return out.getvalue()


def swollen(b):
    """The same few bytes, saying they are a picture of 16,000 by 11,000."""
    head = b'IHDR' + struct.pack('>II', 16000, 11000) + b[24:29]
    return b[:12] + head + struct.pack('>I', zlib.crc32(head)) + b[33:]


def film(i):
    return ('film%02d' % i).ljust(27, 'x')


def address(i):
    return 'https://image.tmdb.org/t/p/w1280/%s.jpg' % film(i)


class Web(BaseHTTPRequestHandler):
    asked, service, shelf = [], 'good', 'good'

    def log_message(self, *a):
        pass

    def do_GET(self):
        Web.asked.append(self.path)
        how = Web.service if self.path.endswith('.png') else Web.shelf
        if how.isdigit():
            self.send_error(int(how))
            return
        if how == 'moved' and not self.path.startswith('/new/'):
            self.send_response(302)
            self.send_header('Location', '/new' + self.path)
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        if how == 'silent':
            time.sleep(4)
            return
        whole = CUT if self.path.endswith('.png') else ON_SHELF
        parts = later62.unpacked(ON_SHELF)
        answer = {'good': lambda: whole, 'junk': lambda: b'<html>hello</html>', 'cut short': lambda: whole[:len(whole) * 2 // 3], 'empty': lambda: b'',
                  'nobody': lambda: png(outline(lambda d: None)), 'huge': lambda: png(Image.new('L', (6000, 6000), 255)),
                  'tiny': lambda: png(Image.new('L', (20, 20), 255)), 'another line': lambda: whole.replace(LINE.encode(), b'../../../x.'),
                  'a swollen outline': lambda: later62.packed(LINE, swollen(parts[1]), parts[2]), 'a swollen shadow': lambda: later62.packed(LINE, parts[1], swollen(parts[2])),
                  'drip': lambda: whole, 'moved': lambda: whole}[how]()
        self.send_response(200)
        self.send_header('Content-Length', str(len(answer)))
        self.end_headers()
        if how != 'drip':
            self.wfile.write(answer)
            return
        try:
            for i in range(80):
                self.wfile.write(answer[i:i + 1])
                time.sleep(.05)
        except OSError:         # nobody listens any more
            pass


class Device(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Web)
        cls.at = 'http://127.0.0.1:%d' % cls.server.server_port
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Web.asked.clear()
        READ.clear()
        Web.service = Web.shelf = 'good'
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        self.said = []

    def new(self, service=None, shelf='', small=''):
        """The device's own worker, as after a start of Kodi. service: '' is none."""
        worker = later62.Later(str(self.root), self.at if service is None else service, self.said.append, shelf, small)
        self.addCleanup(worker.stop)
        return worker

    def wait(self, ask, seconds=8):
        end = time.time() + seconds
        while time.time() < end:
            got = ask()
            if got:
                return got
            time.sleep(.01)
        self.fail('nothing came. %s' % self.said)

    def files(self, folder=None):
        return sorted(f.name for f in (folder or self.root).iterdir() if f.name not in ('asked.json', 'soft.json'))

    def kept(self):
        return json.loads((self.root / 'more.json').read_text())

    def quiet(self, count):
        time.sleep(.08)
        self.assertEqual(len(Web.asked), count, Web.asked)


class NewFilms(Device):
    def test_a_new_film_is_asked_for_once_and_for_ever(self):
        a = self.new()
        a.want(address(1), 'R', True)
        got = self.wait(a.take)
        self.assertEqual(got[0], address(1))
        self.assertRegex(got[1], WAY)
        self.assertEqual((got[1][0], got[1][2]), ('R', '1'), 'somebody on the left: the words stand on the right')
        self.assertEqual(self.files(), sorted([film(1) + '.png', film(1) + 's.png', 'more.json']))
        self.assertEqual(self.kept(), {film(1): got[1]})
        self.assertEqual(Image.open(self.root / (film(1) + '.png')).size, (960, 540))
        a.want(address(1), 'R', True)
        self.quiet(1)
        self.new().want(address(1), 'R', True)
        self.quiet(1)       # nor after a restart

    def test_a_film_with_nobody_in_it_is_remembered_too(self):
        Web.service = 'nobody'
        a = self.new()
        a.want(address(1), 'R', True)
        self.assertEqual(self.wait(a.take)[1][2], '0')
        self.assertEqual(self.files(), ['more.json'])
        a.want(address(1), 'R', True)
        self.quiet(1)

    def test_a_broken_answer_changes_nothing_and_is_not_asked_for_again_at_once(self):
        a = self.new()
        for i, how in enumerate(('junk', 'cut short', 'empty', 'huge', 'tiny')):
            with self.subTest(how):
                Web.service = how
                Web.asked.clear()
                a.want(address(i), 'R', True)
                self.wait(lambda: a.bad.get(film(i)))
                self.assertIsNone(a.take())
                self.assertEqual(self.files(), [])
                a.want(address(i), 'R', True)
                self.quiet(1)
        Web.service = 'good'
        a.want(address(9), 'R', True)
        self.wait(a.take)       # and it goes on with the next one

    def test_a_service_that_says_no_is_left_alone(self):
        a = self.new()
        Web.service = '404'
        a.want(address(1), 'R', True)
        self.wait(lambda: a.bad.get(film(1), 0) > time.time() + 6 * 86400)
        self.assertEqual(a.closed, 0, 'only this film')
        for how in ('429', '503'):      # enough for today, enough for this month
            a.closed = 0
            Web.service = how
            Web.asked.clear()
            a.want(address(int(how)), 'R', True)
            self.wait(lambda: a.closed > time.time() + 3600)
            a.want(address(3), 'R', True)
            self.quiet(1)

    def test_without_a_network_the_film_stays_in_its_window(self):
        a = self.new('http://127.0.0.1:9')
        a.want(address(1), 'R', True)
        self.wait(lambda: a.bad.get(film(1), 0) > time.time() + 500)
        self.assertIsNone(a.take())
        self.assertFalse(a.fine, 'nothing is waited for the next time')

    def test_without_a_service_nothing_runs(self):
        a = self.new('')
        a.want(address(1), 'R', True)
        self.quiet(0)
        self.assertIsNone(a.thread)

    def test_only_pictures_of_the_film_database_are_ever_asked_for(self):
        a = self.new()
        for path in ('', 'special://skin/media/x.png', 'https://example.com/a.jpg', 'https://image.tmdb.org/t/p/w1280/../../x.jpg', 'C:/films/fanart.jpg',
                     'https://image.tmdb.org.example.com/t/p/w1280/%s.jpg' % film(1), address(1) + '?a=b'):
            a.want(path, 'R', True)
        self.quiet(0)

    def test_one_device_asks_for_so_many_a_day(self):
        a = self.new()
        a.count()
        a.asked = later62.MOST - 1
        a.want(address(1), 'R', True)
        self.wait(a.take)
        b = self.new()                  # Kodi was opened again: the day goes on
        b.want(address(2), 'R', True)
        self.wait(lambda: b.closed)
        self.quiet(1)
        (Path(self.root) / 'asked.json').write_text('[1, 999]')
        self.assertEqual(self.new().count(), 0, 'another day')

    def test_the_first_look_gives_a_film_its_own_light(self):
        a = self.new('')
        a.look(address(1))
        self.wait(lambda: address(1) in a.lights)
        colour, side = a.lights[address(1)]
        self.assertRegex(colour, '^[0-9A-F]{6}$')
        self.assertIn(side, 'LR')

    def test_a_broken_list_is_begun_again(self):
        (self.root / 'more.json').write_bytes(b'{"a": ')
        self.assertEqual(self.new().more, {})

    def test_the_device_does_not_fill_up(self):
        a = self.new()
        with mock.patch.object(later62, 'KEEP', 3):
            for i in range(5):
                a.want(address(i), 'R', True)
                self.wait(a.take)
                time.sleep(.02)
        self.assertEqual([n for n in self.files() if n.endswith('s.png')], [film(i) + 's.png' for i in (2, 3, 4)])
        self.assertEqual(sorted(self.kept()), [film(i) for i in (2, 3, 4)])


class Shelf(Device):
    def test_a_known_film_comes_ready_from_the_shelf(self):
        a = self.new('', self.at + '/films/')
        self.assertTrue(a.fine)
        a.want(address(1), 'L', True, LINE)
        self.assertEqual(self.wait(a.take), (address(1), LINE))
        self.assertEqual(Web.asked, ['/films/%s.onx' % film(1)])
        self.assertEqual(READ, [], 'nothing is left to do here')
        self.assertEqual(Image.open(self.root / (film(1) + 's.png')).size, (160, 90))
        a.want(address(1), 'L', True, LINE)
        self.quiet(1)
        (self.root / (film(1) + '.png')).unlink()       # gone from the device: fetched again
        a.want(address(1), 'L', True, LINE)
        self.wait(a.take)

    def test_one_that_is_missing_there_is_cut_by_the_service(self):
        Web.shelf = '404'
        a = self.new(None, self.at)
        a.want(address(1), 'R', True, LINE)
        self.wait(a.take)
        self.assertEqual(Web.asked, ['/%s.onx' % film(1), '/%s.png' % film(1)])
        b = self.new('', self.at)
        b.want(address(2), 'R', True, LINE)
        self.wait(lambda: b.bad.get(film(2), 0) > time.time() + 1000)
        self.assertIsNone(b.take())

    def test_a_broken_one_is_not_believed(self):
        for i, how in enumerate(('junk', 'cut short', 'empty', 'another line', 'a swollen outline', 'a swollen shadow', '500')):
            with self.subTest(how):
                Web.shelf = how
                a = self.new(None, self.at)
                a.want(address(i), 'R', True, LINE)
                self.wait(lambda: a.bad.get(film(i)))
                self.assertIsNone(a.take())
                self.assertEqual(self.files(), [])

    def test_an_answer_that_only_drips_in_is_given_up(self):
        Web.shelf = 'drip'
        a = self.new(None, self.at)
        with mock.patch.object(later62, 'WAIT', .3):
            a.want(address(1), 'R', True, LINE)
            self.wait(lambda: a.bad.get(film(1)), 3)
        self.assertEqual((a.take(), self.files()), (None, []))

    def test_the_end_does_not_wait_for_a_slow_answer(self):
        """Kodi was told to close, or another look was chosen: a thread that goes on reading would hold it up."""
        Web.shelf = 'drip'
        a = self.new('', self.at)
        a.want(address(1), 'R', True, LINE)
        self.wait(lambda: Web.asked)
        a.stop()
        a.thread.join(1.5)
        self.assertFalse(a.thread.is_alive())

    def test_the_end_is_seen_between_two_pieces_as_well(self):
        """Closing the line wakes the reader; on a device where it does not, the next piece is the last one."""
        class Slow:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def read1(self, n):
                time.sleep(.02)
                return b'x'
        a = self.new('', self.at)
        a.opener = mock.Mock(open=lambda *k, **w: Slow())
        threading.Timer(.15, lambda: setattr(a, 'end', True)).start()
        start = time.monotonic()
        with self.assertRaisesRegex(ValueError, 'ended'):
            a.load(address(1))
        self.assertLess(time.monotonic() - start, 1)

    def test_nor_for_a_server_that_says_nothing(self):
        """It took Kodi 5.2 seconds to close while a request hung, against 1.9 without one."""
        for how, at in (('silent', self.at), ('good', 'http://10.255.255.1')):      # one that does not answer, and one that is not reached
            Web.shelf = how
            Web.asked.clear()
            a = self.new('', at)
            a.want(address(1), 'R', True, LINE)
            if how == 'silent':
                self.wait(lambda: Web.asked)
                time.sleep(.1)
            else:
                time.sleep(.3)
            start = time.monotonic()
            a.stop()
            a.thread.join(9)
            self.assertFalse(a.thread.is_alive())
            self.assertLess(time.monotonic() - start, 1 if how == 'silent' else later62.REACH + 1, how)
            self.assertEqual(self.files(), [])

    def test_the_shelf_may_move(self):
        """An address that sends on to another one: so the shelf can be put elsewhere without a new version of the skin."""
        Web.shelf = 'moved'
        a = self.new('', self.at)
        a.want(address(1), 'R', True, LINE)
        self.assertTrue(self.wait(a.take))
        self.assertEqual([x.split('/')[1] for x in Web.asked], [Web.asked[0].split('/')[1], 'new'])

    def test_when_the_outline_is_there_everything_is(self):
        """The loop takes a film as soon as its outline is on the device; the power may go at any moment."""
        order, whole = [], later62.whole
        with mock.patch.object(later62, 'whole', lambda f, b: (order.append(os.path.basename(f)), whole(f, b))):
            a = self.new('', self.at)
            a.want(address(1), 'R', True, LINE)
            self.wait(a.take)
        self.assertEqual(order, ['soft.json', film(1) + 's.png', film(1) + '.png', 'more.json'])

    def test_what_it_may_take(self):
        self.assertLessEqual(later62.KEEP * 20, 20000, 'KB of a small device')
        self.assertLessEqual(later62.MOST, 20, 'questions of one device a day: the free day is shared by all of them')
        self.assertLessEqual((later62.WAIT, later62.LARGEST), (30, 500000))

    def test_it_goes_on_while_the_service_rests(self):
        a = self.new(None, self.at)
        a.closed = time.time() + 999
        a.want(address(1), 'R', True, LINE)
        self.wait(a.take)
        Web.shelf = '404'
        a.want(address(2), 'R', True)
        self.wait(lambda: a.bad.get(film(2)))
        a.want(address(2), 'R', True)
        self.quiet(2)
        self.assertNotIn('/%s.png' % film(2), Web.asked)

    def test_one_this_version_does_not_know_is_looked_for_there_first(self):
        """The shelf grows between the versions of the skin, and a film that is found there costs the service nothing."""
        a = self.new(None, self.at)
        a.want(address(1), 'R', True)
        self.assertEqual(self.wait(a.take), (address(1), LINE))
        self.assertEqual((Web.asked, a.count()), (['/%s.onx' % film(1)], 0))
        Web.shelf = '404'
        a.want(address(2), 'R', True)
        self.wait(a.take)
        self.assertEqual((Web.asked[1:], a.count()), (['/%s.onx' % film(2), '/%s.png' % film(2)], 1))
        Web.shelf = 'good'
        b = self.new('', self.at)               # and it is enough by itself
        b.want(address(3), 'L', True)
        self.assertEqual(self.wait(b.take), (address(3), LINE))


class Addresses(unittest.TestCase):
    def test_the_shelf_and_the_service_stand_behind_one_door(self):
        found = dict(re.findall(r"(?m)^(SERVER|SHELF) = '([^']*)'", (SCRIPTS / 'deep62.py').read_text(encoding='utf8')))
        self.assertRegex(found['SERVER'], r'^https://[a-z0-9-]+[.]pages[.]dev/cut$')          # nothing is ever asked in the open
        self.assertEqual(found['SHELF'], found['SERVER'][:-3] + 'shelf')


class Cards(Device):
    """The small ones above the edge of the cards are made here, from the film's picture as Kodi has it and its outline."""
    def setUp(self):
        super().setUp()
        self.small = self.root / 'small'

    def cut(self, who=standing):
        path = self.root / 'outline.png'
        path.write_bytes(png(outline(who)))
        return str(path)

    def listed(self):
        return json.loads((self.small / 'cards.json').read_text())

    def test_what_rises_above_the_card(self):
        card = cut62.card(photo(), outline(standing))
        alpha = card.getchannel('A')
        self.assertEqual((card.size, card.mode, alpha.getextrema()), ((400, 60), 'RGBA', (0, 255)))
        self.assertEqual(alpha.getpixel((5, 5)), 0)
        self.assertGreater(alpha.getpixel((112, 40)), 250, 'the head')
        self.assertLess(alpha.getpixel((112, 59)), 40, 'it ends softly, inside the card')
        self.assertLess(sum(abs(a - b) for a, b in zip(card.getpixel((112, 40)), (220, 170, 140))), 40, 'in its own colours')
        self.assertIsNone(cut62.card(photo(), outline(lying)), 'nobody rises above the edge')
        whole = cut62.card(photo(), outline(standing), True)
        self.assertEqual((whole.size, whole.mode), ((480, 270), 'RGBA'))
        self.assertGreater(whole.getpixel((135, 260))[3], 250)

    def test_they_are_made_once_and_known_after_a_restart(self):
        a, path = self.new('', small=str(self.small)), self.cut()
        for key in ('m550', 'wm550'):
            a.card(key, address(1), path)
        self.wait(lambda: len(a.cards) == 2)
        self.assertEqual(self.listed(), {'m550': film(1), 'wm550': film(1)})
        self.assertEqual(self.files(self.small), ['cards.json', 'm550.png', 'wm550.png'])
        self.assertEqual(self.new('', small=str(self.small)).cards, a.cards)

    def test_one_nobody_rises_from_is_remembered_without_a_picture(self):
        a = self.new('', small=str(self.small))
        a.card('m1', address(1), self.cut(lying))
        self.wait(lambda: a.cards)
        self.assertEqual(self.listed(), {'m1': film(1) + '-'})
        self.assertEqual(self.files(self.small), ['cards.json'])

    def test_a_missing_outline_stops_nobody_else(self):
        a, path = self.new('', small=str(self.small)), self.cut()
        a.card('m1', address(1), path + 'x')
        self.wait(lambda: a.bad.get('m1', 0) > time.time() + 500)
        a.card('m2', address(1), path)
        self.wait(lambda: a.cards)
        self.assertEqual(list(a.cards), ['m2'])

    def test_they_do_not_fill_the_device(self):
        a, path = self.new('', small=str(self.small)), self.cut()
        with mock.patch.object(later62, 'CARDS', 3), mock.patch.object(later62, 'FULLS', 1):
            for key in ['m%d' % i for i in range(6)] + ['wm1', 'wm2']:
                a.card(key, address(1), path)
            self.wait(lambda: 'wm2' in a.cards)
        self.assertEqual(sorted(a.cards), ['m3', 'm4', 'm5', 'wm2'])
        self.assertEqual(self.files(self.small), ['cards.json', 'm3.png', 'm4.png', 'm5.png', 'wm2.png'])

    def test_the_film_on_the_screen_goes_first(self):
        a, path, order = self.new(small=str(self.small)), self.cut(), []
        film_, card_ = a.one, a.little
        a.one = lambda *x: (order.append('film'), film_(*x))
        a.little = lambda *x: (order.append('card'), card_(*x))
        a.thread = object()         # nothing runs yet
        for i in range(3):
            a.card('m%d' % i, address(i), path)
        a.want(address(7), 'R', True)
        a.thread = None
        a.go()
        self.wait(lambda: len(a.cards) == 3)
        self.assertEqual(order, ['film', 'card', 'card', 'card'])


class Outline(unittest.TestCase):
    """cut62.ready: from an outline and the film's picture to the line, the mask and the shadow the stage uses."""
    def test_the_words_stand_where_nobody_does(self):
        right = photo().transpose(Image.FLIP_LEFT_RIGHT), outline(standing).transpose(Image.FLIP_LEFT_RIGHT)
        for im, raw, side in ((photo(), outline(standing), 'R'), (*right, 'L')):
            line, mask, soft, why = cut62.ready(raw, im)
            self.assertEqual((why, line[0], line[2]), ('', side, '1'))
            self.assertRegex(line, WAY)
            self.assertEqual((mask.size, mask.mode, soft.size, soft.mode), ((960, 540), 'LA', (160, 90), 'LA'))
            alpha = mask.getchannel('A')
            at = (270, 130) if side == 'R' else (690, 130)      # the middle of the head
            self.assertGreater(alpha.getpixel(at), 250)
            self.assertEqual(alpha.getpixel((960 - at[0], 60)), 0)

    def test_an_outline_of_everything_or_of_nothing_is_no_outline(self):
        for who in (lambda d: None, lambda d: d.rectangle((0, 0) + SIZE, fill=255), lambda d: d.ellipse((600, 300, 640, 340), fill=255)):
            line, mask, soft, why = cut62.ready(outline(who), photo())
            self.assertRegex(line, r'^[LR]00[0-9A-F]{6}0-$', 'the film stands whole in its window, in its own light')
            self.assertEqual((mask, soft), (None, None))
            self.assertTrue(why)


class Edge(unittest.TestCase):
    """cut62.crisp: whoever steps out has the edge a person has, not a blurred one; and nothing of the wall behind them comes along."""
    @staticmethod
    def side(ramp, high=255):
        """Somebody on the left, nobody on the right, and between them so many pixels of both."""
        im = Image.new('L', (960, 540), 0)
        ImageDraw.Draw(im).rectangle((0, 0, 399, 540), fill=high)
        for i in range(ramp):
            ImageDraw.Draw(im).line((400 + i, 0, 400 + i, 540), fill=int(high * (ramp - i) / (ramp + 1.)))
        return im

    @staticmethod
    def row(im, y=270):
        return list(im.crop((380, y, 430, y + 1)).tobytes())

    @staticmethod
    def width(row):
        """How far it is from somebody to nobody."""
        high = max(row)
        return sum(.08 * high < v < .92 * high for v in row)

    def test_it_is_sharper_and_hardly_larger(self):
        for ramp in (2, 3, 4):          # (of an outline's own pixels: two of a television's)
            with self.subTest(ramp=ramp):
                was, now = self.row(self.side(ramp)), self.row(cut62.crisp(self.side(ramp)))
                self.assertLess(self.width(now), .72 * self.width(was))
                self.assertGreaterEqual(self.width(now), 1, 'a stair is no edge either')
                self.assertTrue(all(b == 0 for a, b in zip(was, now) if a == 0), 'where nobody was is still nobody')
                half = lambda row: sum(v / 255. for v in row)
                self.assertTrue(0 < half(now) - half(was) < 1.2, half(now) - half(was))

    def test_whoever_goes_out_softly_still_does(self):
        im = Image.new('L', (960, 540), 255)
        for y in range(300, 400):
            ImageDraw.Draw(im).line((0, y, 960, y), fill=int(255 * (400 - y) / 100.))
        ImageDraw.Draw(im).rectangle((0, 400, 960, 540), fill=0)
        a, b = im.crop((480, 280, 481, 420)).tobytes(), cut62.crisp(im).crop((480, 280, 481, 420)).tobytes()
        self.assertLessEqual(max(abs(x - y) for x, y in zip(a, b)), 8)
        self.assertEqual(sorted(b, reverse=True), list(b))

    def test_no_bright_line_round_somebody_half_gone(self):
        now = cut62.crisp(self.side(4, 120))
        self.assertLessEqual(max(now.tobytes()), 120)
        self.assertEqual(self.row(now)[0], 120)

    def test_every_new_outline_gets_it(self):
        with mock.patch.object(cut62, 'crisp', side_effect=cut62.crisp) as crisp:
            mask = cut62.ready(outline(standing), photo())[1]
        self.assertEqual(crisp.call_count, 1)
        self.assertEqual(mask.size, (960, 540))

    def test_the_ones_that_travel_with_the_skin_have_it_too(self):
        there = [f for f in (SCRIPTS.parent / 'media/povil/deep/films').glob('*.png') if not f.stem.endswith('s') or not f.with_name(f.stem[:-1] + '.png').exists()]
        self.assertGreater(len(there), 50)
        wide = []
        for f in there[::4]:
            im = Image.open(f).getchannel('A')
            for y in range(150, 400, 25):
                row = im.crop((0, y, 960, y + 1)).tobytes()
                for x in range(20, 940):
                    if row[x] > 250 and row[x + 1] <= 250 and min(row[x + 1:x + 9]) < 5 and row[x - 8] > 250:
                        wide.append(next(i for i in range(1, 9) if row[x + i] < 5))
        self.assertGreater(len(wide), 100)
        self.assertLessEqual(sorted(wide)[len(wide) // 2], 4, 'five or six before')


class Kept(Device):
    """The outlines on the shelf, and those a device has from the days of 4.0.0, were made with the softer edge."""
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(later62, 'REST', .01))

    def soft_one(self, n):
        im = Image.merge('LA', (Image.new('L', (960, 540), 255), Edge.side(5)))
        (self.root / (film(n) + '.png')).write_bytes(png(im))
        (self.root / (film(n) + 's.png')).write_bytes(png(Image.new('LA', (160, 90), (255, 60))))
        return im

    def alpha(self, n):
        """The outline of a film, as a number: unittest would spend hours on what differs between two whole pictures."""
        return zlib.crc32(Image.open(self.root / (film(n) + '.png')).getchannel('A').tobytes())

    @staticmethod
    def crisp():
        return zlib.crc32(cut62.crisp(Edge.side(5)).tobytes())

    def test_one_from_the_shelf_gets_todays_edge(self):
        soft = png(Image.merge('LA', (Image.new('L', (960, 540), 255), Edge.side(5))))
        with mock.patch.dict(globals(), ON_SHELF=later62.packed(LINE, soft, png(Image.new('LA', (160, 90), (255, 60))))):
            a = self.new('', shelf=self.at + '/shelf')
            a.want(address(1), 'R', True)
            self.wait(a.take)
        self.assertEqual(self.alpha(1), self.crisp())

    def test_those_already_here_are_drawn_again_once(self):
        for n in (1, 2, 3):
            self.soft_one(n)
        (self.root / 'more.json').write_text(json.dumps({film(n): LINE for n in (1, 2, 3)}))
        a = self.new('')
        self.assertEqual(sorted(a.old), sorted(film(n) for n in (1, 2, 3)))
        soft, age = [self.alpha(n) for n in (1, 2, 3)], [os.path.getmtime(self.root / (film(n) + '.png')) for n in (1, 2, 3)]
        a.go()
        time.sleep(.2)
        self.assertEqual((len(a.old), [self.alpha(n) for n in (1, 2, 3)]), (3, soft), 'somebody is watching, or walking about')
        a.calm = True
        a.wake.set()
        self.wait(lambda: not a.old and self.alpha(3) == self.crisp())
        time.sleep(.1)
        a.stop()
        now = [self.alpha(n) for n in (1, 2, 3)]
        self.assertEqual(now, [self.crisp()] * 3)
        self.assertEqual([os.path.getmtime(self.root / (film(n) + '.png')) for n in (1, 2, 3)], age, 'the oldest still go first when the device fills up')
        b = self.new('')            # the next start of Kodi
        self.assertEqual(b.old, [])
        self.assertEqual([self.alpha(n) for n in (1, 2, 3)], now)

    def test_one_the_shelf_calls_sharp_is_taken_as_it_is(self):
        """A second time the edge would eat into the figure. (The shelf may be filled again one day, with outlines as they are made now.)"""
        sharp = png(Image.merge('LA', (Image.new('L', (960, 540), 255), cut62.crisp(Edge.side(5)))))
        with mock.patch.dict(globals(), ON_SHELF=later62.packed(LINE, sharp, png(Image.new('LA', (160, 90), (255, 60))), True)):
            a = self.new('', shelf=self.at + '/shelf')
            a.want(address(1), 'R', True)
            self.wait(a.take)
        self.assertEqual((self.root / (film(1) + '.png')).read_bytes(), sharp)

    def test_one_that_went_and_came_again_is_not_drawn_twice(self):
        self.soft_one(1)
        (self.root / 'more.json').write_text(json.dumps({film(1): LINE}))
        a = self.new()
        self.assertEqual(a.old, [film(1)])
        for x in ('', 's'):
            (self.root / (film(1) + x + '.png')).unlink()
        a.want(address(1), 'R', True)
        self.wait(a.take)
        self.assertEqual((a.old, json.loads((self.root / 'soft.json').read_text())), ([], []))

    def test_what_comes_today_is_not_drawn_again_tomorrow(self):
        a = self.new()
        self.assertEqual(a.old, [])
        a.want(address(1), 'R', True)
        self.wait(a.take)
        self.assertEqual(self.new().old, [])

    def test_one_that_cannot_be_drawn_again_stays_as_it_is(self):
        self.assertEqual(later62.sharper(b'not a picture'), b'not a picture')
        soft = png(Image.new('LA', (960, 540), (255, 90)))
        with mock.patch.object(cut62, 'crisp', side_effect=MemoryError):
            self.assertEqual(later62.sharper(soft), soft)
        (self.root / (film(1) + '.png')).write_bytes(b'not a picture')
        (self.root / (film(1) + 's.png')).write_bytes(b'nor this')
        self.soft_one(2)
        (self.root / 'more.json').write_text(json.dumps({film(n): LINE for n in (1, 2)}))
        a = self.new('')
        a.calm = True
        a.go()
        self.wait(lambda: self.alpha(2) == self.crisp())
        self.assertEqual((self.root / (film(1) + '.png')).read_bytes(), b'not a picture')
        self.assertEqual((a.old, a.thread.is_alive()), ([], True))

    def test_a_device_that_is_full_leaves_them_alone(self):
        self.soft_one(1)
        with mock.patch.object(later62, 'whole', side_effect=OSError(28, 'full')):
            self.assertEqual(self.new('').old, [])


if __name__ == '__main__':
    unittest.main()
