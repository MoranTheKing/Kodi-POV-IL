"""MoranSubs 0.3.139: Kodi closes at once, also while a translation is on its way (closing.py).

QA Kodi 21.3, 30 Dec 2026: closed while Gemini was being waited for it stood there for 42 s (a translation picked by
hand) or did not close at all (the automatic one)."""
import _thread
import ast
import contextlib
import http.client
import importlib
import importlib.util
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / 'service.subtitles.kodipovilai'
sys.path.insert(0, str(ROOT / 'tests'))
import test_ai_parts as parts        # noqa: E402  (a whole translation without Kodi)

# A program of its own: were its ends of the lines ours too, cutting them would wake the one who waits. On Windows only a
# line that is closed in earnest does that.
SERVER = r'''
import http.server, ssl, sys, threading, time
class Answer(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        time.sleep(float(self.path.rsplit('/', 1)[1]))
        body = b'x' * 30000
        self.send_response(200); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    def handle_error(self, *a): pass
open_, locked = Server(('127.0.0.1', 0), Answer), Server(('127.0.0.1', 0), Answer)
try:
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.maximum_version = ssl.TLSVersion.TLSv1_2; c.set_ciphers('aNULL:@SECLEVEL=0')
    locked.socket = c.wrap_socket(locked.socket, server_side=True)
    threading.Thread(target=locked.serve_forever, daemon=True).start(); port = locked.server_port
except Exception:
    port = 0
print(open_.server_port, port, flush=True)
open_.serve_forever()
'''


class Kodi(object):
    """Its two words: that it closes (System.OnQuit), and that this script has to stop. A monitor made after either never
    hears it, and one hears only while its own thread waits in it."""
    def __init__(self):
        self.quit, self.stop, self.monitors = threading.Event(), threading.Event(), []
        kodi = self

        class Monitor(object):
            def __init__(self):
                self.deaf = kodi.quit.is_set() or kodi.stop.is_set()
                self.thread = threading.get_ident()
                kodi.monitors.append(self)

            def abortRequested(self):
                return kodi.stop.is_set() and not self.deaf

            def waitForAbort(self, seconds):
                if seconds <= 0:
                    raise AssertionError('Kodi waits for ever on 0')
                if threading.get_ident() != self.thread:
                    raise AssertionError('told only in the thread that made it')
                stopped = kodi.stop.wait(seconds) and not self.deaf
                if kodi.quit.is_set() and not self.deaf:
                    self.onNotification('xbmc', 'System.OnQuit', '{"exitcode":0}')
                return stopped

            def onNotification(self, sender, method, data):
                pass
        self.xbmc = types.SimpleNamespace(Monitor=Monitor)


def load():
    spec = importlib.util.spec_from_file_location('closing_under_test', ADDON / 'resources/lib/closing.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Closing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.program = subprocess.Popen([sys.executable, '-c', SERVER], stdout=subprocess.PIPE, text=True)
        cls.open, cls.locked = (int(p) for p in cls.program.stdout.readline().split())

    @classmethod
    def tearDownClass(cls):
        cls.program.kill()
        cls.program.stdout.close()
        cls.program.wait()

    def setUp(self):
        self.assertFalse(hasattr(socket.socket.__init__, 'known_to_closing'),
                         'a test before this one ran service.py or default.py, and left the sockets changed')
        self.kodi = Kodi()
        for patched in (mock.patch.dict(sys.modules, xbmc=self.kodi.xbmc),
                        mock.patch.object(socket.socket, '__init__', socket.socket.__init__),
                        mock.patch.object(socket.socket, 'connect', socket.socket.connect),
                        mock.patch.object(socket.SocketIO, 'readinto', socket.SocketIO.readinto),
                        mock.patch.object(ssl.SSLSocket, 'do_handshake', ssl.SSLSocket.do_handshake)):
            patched.start()
            self.addCleanup(patched.stop)
        self.closing = load()
        # other test files leave threads behind: only the ones this test starts are "ours"
        before, every = set(threading.enumerate()), threading.enumerate
        patched = mock.patch.object(threading, 'enumerate', lambda: [
            t for t in every() if t not in before or t is threading.main_thread()])
        patched.start()
        self.addCleanup(patched.stop)
        self.addCleanup(self.kodi.stop.set)
        fell = []
        patched = mock.patch.object(threading, 'excepthook', lambda args: args.exc_type is SystemExit or fell.append(args.exc_value))
        patched.start()
        self.addCleanup(self.assertEqual, fell, [])
        self.addCleanup(patched.stop)

    def line(self, locked=False, timeout=30):
        if not locked:
            return http.client.HTTPConnection('127.0.0.1', self.open, timeout=timeout)
        if not self.locked:
            self.skipTest('this Python makes no line without a certificate')
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        context.maximum_version = ssl.TLSVersion.TLSv1_2
        context.set_ciphers('aNULL:@SECLEVEL=0')
        return http.client.HTTPSConnection('127.0.0.1', self.locked, timeout=timeout, context=context)

    def asks(self, seconds, locked=False, tries=1):
        """A thread that asks and waits like ours do: what is an Exception is tried again. Returns (thread, what came)."""
        came, out = [], threading.Event()

        def ask():
            for _ in range(tries):
                try:
                    line = self.line(locked)
                    line.connect()
                    line.request('GET', '/%s' % seconds)
                    out.set()
                    came.append(len(line.getresponse().read()))
                    return
                except Exception as e:
                    came.append(e)
                except SystemExit:
                    came.append('ended')
                    raise
        thread = threading.Thread(target=ask, daemon=True)
        thread.start()
        self.assertTrue(out.wait(20))
        return thread, came

    def ended(self, thread, within):
        start = time.monotonic()
        thread.join(within)
        self.assertFalse(thread.is_alive(), 'still waiting')
        return time.monotonic() - start


class TheWord(Closing):
    def test_whoever_waits_for_an_answer_is_let_go(self):
        for locked in (False, True):
            for word in ('stop', 'quit'):
                with self.subTest(locked=locked, word=word), self.closing.watch():
                    thread, came = self.asks(60, locked, tries=3)
                    getattr(self.kodi, word).set()
                    self.ended(thread, 5)
                    self.assertEqual(came, ['ended'], 'neither tried again nor taken for "nothing found"')
                getattr(self.kodi, word).clear()

    def test_so_is_whoever_only_begins(self):
        silent = socket.create_server(('127.0.0.1', 0))         # takes a caller, and says nothing
        self.addCleanup(silent.close)
        line = socket.socket()
        self.addCleanup(line.close)
        with self.closing.watch():
            came = []

            def ask():
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
                try:
                    context.wrap_socket(socket.create_connection(silent.getsockname(), timeout=30))
                except Exception as e:
                    came.append(e)
                except SystemExit:
                    came.append('ended')
            thread = threading.Thread(target=ask, daemon=True)
            thread.start()
            time.sleep(.5)
            self.kodi.stop.set()
            self.ended(thread, 5)
            self.assertEqual(came, ['ended'], 'it shook hands')
        self.closing._gone.add(line)
        with self.assertRaises(SystemExit):
            line.connect(silent.getsockname())

    def test_what_is_nearly_done_may_end(self):
        with self.closing.watch():
            thread, came = self.asks(.5)
            self.kodi.stop.set()
            self.ended(thread, 5)
        self.assertEqual(came, [30000])

    def test_nobody_opens_a_new_line(self):
        with self.closing.watch():
            self.kodi.quit.set()
            self.assertTrue(self.closing.wait(5))
            tried = []
            with self.assertRaises(SystemExit):
                for _ in range(3):
                    tried.append(1)
                    with contextlib.suppress(Exception):
                        socket.create_connection(('127.0.0.1', self.open), timeout=5)
            self.assertEqual(len(tried), 1)

    def test_our_own_waits_end(self):
        with self.closing.watch():
            self.assertFalse(self.closing.wait(.01))
            self.assertFalse(self.closing.now())
            threading.Timer(.3, self.kodi.stop.set).start()
            start = time.monotonic()
            self.assertTrue(self.closing.wait(30))
            self.assertLess(time.monotonic() - start, 5)
            self.assertTrue(self.closing.now())
            self.assertTrue(self.closing.wait(-1))

    def test_without_the_word_nothing_changes(self):
        with self.closing.watch():
            thread, came = self.asks(1.6)
            self.ended(thread, 10)
            self.assertEqual(came, [30000])
        with mock.patch.dict(sys.modules, xbmc=None), self.closing.watch():     # (no Kodi to listen to)
            thread, came = self.asks(0)
            self.ended(thread, 10)
        self.assertEqual(came, [30000])


class TheListener(Closing):
    def listener(self):
        return [t for t in threading.enumerate() if t.name == 'MoranSubsClosing']

    def gone(self, within=3):
        until = time.monotonic() + within
        while self.listener() and time.monotonic() < until:
            time.sleep(.02)
        return not self.listener()

    def test_it_goes_with_the_run(self):
        with self.closing.watch():
            time.sleep(.3)
            self.assertEqual(len(self.listener()), 1)
        self.assertTrue(self.gone(), 'Kodi waits for it like for any other thread of the script')

    def test_it_stays_for_what_the_run_left_behind(self):
        with self.closing.watch():
            thread, came = self.asks(60)
        time.sleep(.5)
        self.assertEqual(len(self.listener()), 1)
        self.kodi.stop.set()
        self.ended(thread, 5)
        self.assertEqual(came, ['ended'])
        self.assertTrue(self.gone())

    def test_kodis_own_threads_do_not_hold_it(self):
        there, hold = threading.Event(), threading.Event()
        self.addCleanup(hold.set)

        def kodis():
            threading.current_thread()          # called into our Python once: known to it from then on
            there.set()
            hold.wait()
        _thread.start_new_thread(kodis, ())
        self.assertTrue(there.wait(5))
        with self.closing.watch():
            pass
        self.assertTrue(self.gone())

    def test_two_of_them_do_not_wait_for_each_other(self):
        hold = threading.Event()
        self.addCleanup(hold.set)
        threading.Thread(target=hold.wait, name=self.closing.EAR, daemon=True).start()
        with self.closing.watch():
            self.assertEqual(len(self.listener()), 2)
        until = time.monotonic() + 3
        while len(self.listener()) > 1 and time.monotonic() < until:
            time.sleep(.02)
        self.assertEqual(len(self.listener()), 1)

    def test_it_gives_up_on_one_that_never_ends(self):
        hold = threading.Event()
        self.addCleanup(hold.set)
        with mock.patch.object(self.closing, 'LONGEST', 1.5), self.closing.watch():
            threading.Thread(target=hold.wait, daemon=True).start()
            self.kodi.stop.set()
            time.sleep(.5)
            self.assertEqual(len(self.listener()), 1)
            self.assertTrue(self.gone(5))

    def test_the_same_python_runs_the_next_script(self):
        # (reuselanguageinvoker: Kodi keeps the Python of the last run)
        with self.closing.watch():
            socket.socket().close()
            steps = lambda: (socket.socket.__init__, socket.socket.connect, socket.SocketIO.readinto, ssl.SSLSocket.do_handshake)
            before = steps()
            self.assertTrue(all(step.known_to_closing for step in before))
        self.closing._word.set()
        with self.closing.watch():
            self.assertFalse(self.closing.now())
            thread, came = self.asks(0)
            self.ended(thread, 10)
            self.assertEqual(came, [30000])
            self.assertEqual(steps(), before, 'one layer, not one more with every run')

    def test_a_line_that_is_gone_is_forgotten(self):
        with self.closing.watch():
            line = self.line()
            line.connect()
            self.assertEqual(len(self.closing._lines), 1)
            line.close()
            del line
            self.assertEqual(len(self.closing._lines), 0)

    def test_an_error_inside_the_run_comes_out(self):
        with self.assertRaises(ValueError):
            with self.closing.watch():
                raise ValueError
        self.assertTrue(self.gone())


class BothScripts(unittest.TestCase):
    def test_somebody_listens_from_the_first_step_to_the_last(self):
        for name in ('default.py', 'service.py'):
            with self.subTest(name):
                last = ast.parse((ADDON / name).read_text('utf-8')).body[-1]
                self.assertIsInstance(last, ast.If)
                steps = []

                @contextlib.contextmanager
                def watch():
                    steps.append('listens')
                    yield
                    steps.append('over')
                code = compile(ast.Module(body=[last], type_ignores=[]), name, 'exec')
                scope = {'__name__': '__main__', '_modular_service_yield': False, 'main': lambda: steps.append('main')}
                with mock.patch.dict(sys.modules, {'resources': types.ModuleType('resources'),
                                                   'resources.lib': types.ModuleType('resources.lib'),
                                                   'resources.lib.closing': types.SimpleNamespace(watch=watch)}):
                    exec(code, dict(scope))
                self.assertEqual(steps, ['listens', 'main', 'over'])
                del steps[:]
                with mock.patch.dict(sys.modules, {'resources': types.ModuleType('resources'),
                                                   'resources.lib': types.ModuleType('resources.lib')}):
                    exec(code, dict(scope))
                self.assertEqual(steps, ['main'], 'the subtitles go on without it')


class TheAutomaticRun(unittest.TestCase):
    """A film that goes on while the add-on is stopped, for an update of it: Kodi's screen stands still meanwhile."""

    def test_it_does_not_look_for_the_films_subtitles_any_longer(self):
        closing, asked = load(), []

        class Player(object):
            def getAvailableSubtitleStreams(self):
                asked.append(1)
                if len(asked) == 4:
                    closing._word.set()
                return []

            def isPlayingVideo(self):
                return True
        xbmc = types.SimpleNamespace(Player=Player, sleep=lambda ms: None)
        utils = types.SimpleNamespace(get_bool=lambda key, default=False: True, log=lambda *a, **k: None,
                                      current_video_info=lambda: asked.append('goes on'))
        lib = types.ModuleType('resources.lib')
        lib.closing, lib.kodi_utils, lib.subs_engine_bridge = closing, utils, types.SimpleNamespace(
            have_playback_snapshot=lambda: False)
        with mock.patch.dict(sys.modules, {'xbmc': xbmc, 'resources': types.ModuleType('resources'), 'resources.lib': lib}):
            spec = importlib.util.spec_from_file_location('autosub_closing', ADDON / 'resources/lib/autosub_service.py')
            autosub = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(autosub)
            autosub.snapshot_on_play()
            self.assertEqual(asked, [1, 1, 1, 1])
            self.assertTrue(autosub._closing())
            lib.closing = types.SimpleNamespace(now=lambda: False)
            self.assertFalse(autosub._closing())


class TheQuestions(unittest.TestCase):
    """Kodi's main thread answers them, and it stands still while Kodi stops an add-on: 5 s, if one was on its way."""

    def test_none_is_asked_again_and_again_while_a_film_plays(self):
        source = (ADDON / 'service.py').read_text(encoding='utf-8')
        func = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == '_background_ui_busy')
        for playing, shows, busy, questions in ((True, (), True, 0), (False, (), False, 3), (False, ('Container.IsUpdating',), True, 1)):
            asked = []
            scope = {'xbmc': types.SimpleNamespace(
                Player=lambda: types.SimpleNamespace(isPlaying=lambda: playing),
                getCondVisibility=lambda what: asked.append(what) or what in shows)}
            exec(compile(ast.Module([func], []), 'service.py', 'exec'), scope)
            self.assertIs(scope['_background_ui_busy'](), busy)
            self.assertEqual(len(asked), questions, asked)


class TheTranslation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mods = parts.kodi._load()

    def setUp(self):
        self.closing = self.mods['resources.lib.closing']
        self.folder = tempfile.mkdtemp(prefix='closing_')
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.addCleanup(self.closing._word.clear)

    def pick(self, closes_at, **kw):
        """A translation picked by hand; Kodi closes when part `closes_at` is asked for."""
        def asked(part):
            if part == closes_at:
                self.closing._word.set()
        return parts.Evening(self.mods, self.folder, on_ask=asked, **kw).run()

    def test_no_other_part_is_asked_for(self):
        job = self.pick(4, together=1)
        self.assertEqual([part for _when, part, _n in job.asked], [1, 2, 3, 4])
        self.assertIsNone(job.final)
        self.assertEqual([said for _when, said in job.notices if 'נסו' in said], [], 'nobody is told to try another subtitle')
        self.assertEqual(job.saved, {})
        self.closing._word.clear()
        again = self.pick(None, together=1)
        self.assertNotIn(1, [part for _when, part, _n in again.asked], 'what was finished is kept for the next time')
        self.assertTrue(again.final)

    def test_a_wait_for_a_busy_model_ends(self):
        job = self.pick(2, together=1, script={2: ['busy'] * 20})
        self.assertEqual([part for _when, part, _n in job.asked], [1, 2])
        self.assertLess(job.ended, 6)

    def test_the_place_in_the_queue_is_not_waited_for(self):
        t = self.mods['resources.lib.translate']
        with mock.patch.object(t, '_GEMINI_NEXT_SLOT', [0.0]):
            t._gemini_rate_gate(30)
            threading.Timer(.2, self.closing._word.set).start()
            start = time.monotonic()
            t._gemini_rate_gate(30)
        self.assertLess(time.monotonic() - start, 5)

    def test_the_proofread_hears_it(self):
        # until 0.3.138 it asked a monitor made that moment, and that one is deaf
        t, window = self.mods['resources.lib.translate'], {'ai_subs.live_translate_active': '1',
                                                           'ai_subs.live_translate_source': 'film'}
        gui = types.SimpleNamespace(Window=lambda ident: types.SimpleNamespace(getProperty=lambda k: window.get(k, '')))
        with mock.patch.dict(sys.modules, xbmcgui=gui):
            stopped = t._proofread_stopper('film', lambda: False)
            self.assertFalse(stopped())
            self.closing._word.set()
            self.assertTrue(stopped())

    def test_a_proofread_that_is_cut_is_asked_for_later(self):
        # its file is saved already: were it left as "being proofread", nobody would ask again for six hours
        t, asked, marks, later = self.mods['resources.lib.translate'], [], [], []

        class Cut(parts.Evening):
            def generate(evening, **kw):
                if 'SRT to translate' in kw['prompt']:
                    return parts.Evening.generate(evening, **kw)
                asked.append(kw['model'])
                if len(asked) == 1:
                    raise t.gemini.QuotaExceeded('test: the first model has given all it has for today')
                self.closing._word.set()
                raise SystemExit                    # what whoever waits on a line that was cut gets
        job = Cut(self.mods, self.folder, bools={'gender_proofread': True}, more=[
            mock.patch.object(t, '_gp_try_mark', lambda slot, on, hold=None: marks.append(on)),
            mock.patch.object(t, '_gp_later_add', lambda report, *a, **k: later.append(report.get('why')))]).run()
        self.assertTrue(job.saved)
        self.assertEqual((len(asked), marks, later), (2, [True, True, False, False], ['stopped']))

    def test_without_its_last_repairs_it_is_not_the_finished_one(self):
        with mock.patch.dict(sys.modules, self.mods):
            repairs, heard = importlib.import_module('resources.lib.english_residual'), []

        def repair(*args, cancelled=None, real=repairs.repair, **kw):
            heard.append(cancelled())
            self.closing._word.set()
            heard.append(cancelled())
            return real(*args, cancelled=cancelled, **kw)
        with self.assertRaises(SystemExit):
            self.pick(None, more=[mock.patch.object(repairs, 'repair', repair),
                                  mock.patch.dict(sys.modules, {'resources.lib.english_residual': repairs})])
        self.assertEqual(heard, [False, True], 'the lines left in English are not asked for')
        self.assertEqual([n for _root, _dirs, files in os.walk(os.path.join(self.folder, 'translated'))
                          for n in files if n.endswith('.he.srt')], [])
        self.closing._word.clear()
        again = self.pick(None)
        self.assertEqual(again.asked, [], 'the parts are kept')
        self.assertTrue(again.final and again.saved)

    def test_half_a_search_is_not_kept(self):
        bridge = self.mods['resources.lib.subs_engine_bridge']
        with mock.patch.dict(sys.modules, self.mods):
            match = importlib.import_module('resources.lib.he_sub_match')
            store, home = os.path.join(self.folder, 'avail.json'), {}
            window = types.SimpleNamespace(getProperty=lambda k: home.get(k, ''), setProperty=home.__setitem__)
            with mock.patch.object(bridge, '_cache_dir', lambda: self.folder), \
                    mock.patch.object(bridge, '_cache_key', lambda info: 'film'), \
                    mock.patch.object(bridge, '_release_key', lambda info: ''), \
                    mock.patch.dict(sys.modules, xbmcgui=types.SimpleNamespace(Window=lambda ident: window)), \
                    mock.patch.object(match, '_engine_cache_path', lambda: store):
                self.closing._word.set()
                bridge._cache_put({}, [{'release': 'one'}])
                bridge._recent_put({}, [{'release': 'one'}])
                match._store_avail('movie:1', [], [], 60)
                self.assertEqual((os.listdir(self.folder), home), ([], {}))
                self.closing._word.clear()
                bridge._cache_put({}, [{'release': 'one'}])
                bridge._recent_put({}, [{'release': 'one'}])
                match._store_avail('movie:1', [], [], 60)
                self.assertEqual((sorted(os.listdir(self.folder)), len(home)), (['avail.json', 'film.json'], 1))

    def test_a_trailer_is_not_asked_for_again(self):
        with mock.patch.dict(sys.modules, self.mods):
            trailers = importlib.import_module('resources.lib.trailer_subs')
        self.assertFalse(trailers._sleep(.01))
        asked, failed = [], []

        def ask(key, parts, post=None):
            asked.append(1)
            threading.Timer(.2, self.closing._word.set).start()
            raise trailers.Busy('test')
        start = time.monotonic()
        with mock.patch.object(trailers, 'request_parts', lambda job: ([], None)), \
                mock.patch.object(trailers, '_recently_failed', lambda video, now=None: False), \
                mock.patch.object(trailers, '_count_request', lambda: 1), mock.patch.object(trailers, 'ask', ask), \
                mock.patch.object(trailers, '_failed', lambda *a: failed.append(a)):
            self.assertIsNone(trailers.handle({'v': 'abcdefghijk'}, key='KEY'))
        self.assertLess(time.monotonic() - start, 5)
        self.assertEqual((asked, failed), ([1], []), 'no fault of the trailer: it is asked for at the next start')


if __name__ == '__main__':
    unittest.main()
