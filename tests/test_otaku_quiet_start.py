"""Wizard 0.5.67: Otaku's start-up threads wait two minutes (patches/otaku_quiet_start.py).

5 Dec 2026, the owner and many viewers: Kodi froze right after it started. The log: Otaku's service had just begun its
calendar prefetch (132 requests) when Kodi's add-on update installed a new Otaku; Kodi stopped the service, waited on
the busy thread and "script didn't stop in 5 seconds - let's kill it" -- the freeze. QA Kodi with the patch: the
service stopped during the wait at once (one "waiting on thread", no kill).

Wizard 0.5.116: and once they run they end with Kodi (28 Dec 2026: closing Kodi 21 during the calendar took 11 s, with the
same kill, instead of 3), and what came only in part is not kept.
"""
import concurrent.futures
import importlib.util
import pathlib
import socket
import ssl
import sys
import threading
import time
import types
import unittest
import urllib.request
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATCHES = ROOT / 'plugin.program.kodipovilwizard/resources/libs/patches'


def load(name):
    spec = importlib.util.spec_from_file_location('povil_%s_under_test' % name, PATCHES / ('%s.py' % name))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeMonitor(object):
    def __init__(self, aborted):
        self.aborted, self.waited = aborted, []

    def waitForAbort(self, seconds):
        self.waited.append(seconds)
        time.sleep(min(seconds, 0.01))
        return self.aborted

    def abortRequested(self):
        return self.aborted


class InOtaku(unittest.TestCase):
    """The module in a service of its own: what it lays over Python's lines is taken away again after each test."""
    client = None       # Otaku's resources.lib.ui.client; None: there is no such module

    def setUp(self):
        for owner, name in ((socket.socket, 'connect'), (ssl.SSLSocket, 'do_handshake')):
            self.addCleanup(self.as_it_was, owner, name, vars(owner).get(name))
        ui = types.SimpleNamespace(client=self.client)
        patched = mock.patch.dict(sys.modules, {
            'resources': types.SimpleNamespace(), 'resources.lib': types.SimpleNamespace(ui=ui),
            'resources.lib.ui': ui if self.client else None, 'resources.lib.ui.client': self.client})
        patched.start()
        self.addCleanup(patched.stop)
        self.q = load('otaku_quiet_start')

    @staticmethod
    def as_it_was(owner, name, own):
        if own is not None:
            setattr(owner, name, own)
        elif name in vars(owner):
            delattr(owner, name)


class Later(InOtaku):

    def test_it_runs_after_the_wait(self):
        calls, monitor = [], FakeMonitor(False)
        run = self.q.later(lambda *a, **k: calls.append((a, k)) or 'done', monitor_factory=lambda: monitor)
        self.assertEqual(run(1, x=2), 'done')
        self.assertEqual((calls, monitor.waited[0]), ([((1,), {'x': 2})], 120))

    def test_a_stop_during_the_wait_ends_it_at_once(self):
        calls, monitor = [], FakeMonitor(True)
        run = self.q.later(lambda: calls.append(1), monitor_factory=lambda: monitor)
        self.assertIsNone(run())
        self.assertEqual(calls, [], 'Kodi asked the service to stop: the prefetch never starts')

    def test_two_minutes(self):
        self.assertGreaterEqual(self.q.DELAY_S, 90)

    def test_another_otaku_is_not_touched(self):
        # no resources.lib.ui.client here: the work runs, and nothing was laid over anything
        self.assertEqual(self.q.later(lambda: 'done', monitor_factory=lambda: FakeMonitor(False))(), 'done')
        self.assertNotIn('connect', vars(socket.socket))
        self.assertEqual(self.q._DOOR, [])

    def test_kodi_closes_during_the_wait(self):
        # told that Kodi closes, not yet asked to stop: the work does not begin any more
        calls = []

        class Told(FakeMonitor):
            def waitForAbort(_, seconds):
                self.q._STOP.set()
                return False
        self.assertIsNone(self.q.later(lambda: calls.append(1), monitor_factory=lambda: Told(False))())
        self.assertEqual(calls, [])


class Kodi(object):
    """Its monitors hear the word; the two minutes before the work are over at once."""
    def __init__(self):
        self.word, self.monitors = threading.Event(), 0

    def monitor(kodi):
        class Monitor(object):
            def __init__(self):
                kodi.monitors += 1
                self.first = kodi.monitors % 2

            def waitForAbort(self, seconds):
                return kodi.word.wait(0 if self.first else seconds)

            def abortRequested(self):
                return kodi.word.is_set()
        return Monitor()


class Server(object):
    """Counts who asks. The first `answers` questions are answered at once, the others never."""
    def __init__(self, answers):
        self.answers, self.asked, self.lines, self.full = answers, 0, [], threading.Event()
        self.door = socket.create_server(('127.0.0.1', 0), backlog=50)
        self.address = '127.0.0.1:%d/' % self.door.getsockname()[1]
        self.told = lambda: None
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                line, _ = self.door.accept()
            except OSError:
                return
            self.asked += 1
            self.lines.append(line)
            if self.asked <= self.answers:
                path = line.recv(4096).split(b' ')[1]
                line.sendall(b'HTTP/1.0 200 OK\r\nContent-Length: %d\r\n\r\n%s' % (len(path), path))
                line.close()
            self.told()

    def close(self):
        self.door.close()
        for line in self.lines:
            line.close()


def otakus_request(url, timeout=20):
    """Otaku 5.3.6, resources/lib/ui/client.py, in short: whatever goes wrong, the answer is None."""
    context = ssl.create_default_context()
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context))
        return opener.open(url, timeout=timeout).read().decode()
    except Exception:
        return None


def otakus_parallel_fetch(requests_list, max_workers=None, timeout=30):
    """resources/lib/ui/utils.py, in short: every question goes through a pool of threads."""
    def execute_request(request):
        try:
            return request['func'](*request.get('args', ()), **request.get('kwargs', {}))
        except Exception:
            return None
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers or 4) as executor:
        futures = {executor.submit(execute_request, r): n for n, r in enumerate(requests_list)}
        results = [None] * len(requests_list)
        for future in concurrent.futures.as_completed(futures):
            try:
                results[futures[future]] = future.result()
            except Exception:
                pass
        return results


class EndsWithKodi(InOtaku):
    def setUp(self):
        self.client = types.SimpleNamespace(request=otakus_request)
        super().setUp()
        self.kodi, self.kept = Kodi(), []

    def server(self, answers):
        server = Server(answers)
        self.addCleanup(server.close)
        return server

    def calendar(self, server, questions=60, kind='http://'):
        """Like AnimeScheduleCalendar.get_calendar_data"""
        def one(route):
            for _ in range(2):
                try:
                    answer = self.client.request(kind + server.address + route)
                    if answer:
                        return answer
                    time.sleep(0.2)
                except Exception:
                    time.sleep(0.2)
            return None

        def work():
            try:
                found = otakus_parallel_fetch([{'func': one, 'args': (str(n),), 'kwargs': {}} for n in range(questions)])
                self.kept.append(found)
                return found
            except Exception:
                return []
        return work

    def watch_list(self, server):
        """Like MyAnimeListWLF.get_watchlist_status: page after page, until one does not come"""
        def work():
            try:
                found, page = [], 1
                while True:
                    answer = self.client.request('http://%spage%d' % (server.address, page))
                    if not answer:
                        break
                    found.append(answer)
                    page += 1
                self.kept.append(found)
                return found
            except Exception:
                return []
        return work

    def closed_in_the_middle(self, server, work, asked, factory=None, close=None):
        """Kodi closes when `asked` questions have reached the server; returns how long the work went on."""
        closed = []

        def told():
            if server.asked == asked and not closed:
                closed.append(time.time())
                (close or self.kodi.word.set)()
        server.told = told
        self.assertIsNone(self.q.later(work, monitor_factory=factory)())
        return time.time() - closed[0]

    def test_the_usual_calendar_comes_whole(self):
        server = self.server(60)
        found = self.q.later(self.calendar(server), monitor_factory=self.kodi.monitor)()
        self.assertEqual(found, ['/%d' % n for n in range(60)])
        self.assertEqual((server.asked, len(self.kept)), (60, 1))

    def test_kodi_closes_in_the_middle_of_the_calendar(self):
        # nobody answers: every question would wait for its 20 seconds; with https already for the greeting
        for kind in ('http://', 'https://'):
            with self.subTest(kind=kind):
                self.kodi, server = Kodi(), self.server(0)
                self.q._STOP.clear()
                took = self.closed_in_the_middle(server, self.calendar(server, kind=kind), 4, self.kodi.monitor)
                self.assertLess(took, 3, 'Kodi waits five seconds for a script, then it kills it')
                self.assertEqual(server.asked, 4, 'after the word nobody asks any more')
                self.assertEqual(self.kept, [], 'half a calendar is not kept: the next start fetches it')

    def test_kodi_closes_in_the_middle_of_a_watch_list(self):
        # two pages came, the third is on its way: for Otaku a page that does not come is the end of the list
        server = self.server(2)
        took = self.closed_in_the_middle(server, self.watch_list(server), 3, self.kodi.monitor)
        self.assertLess(took, 3)
        self.assertEqual((server.asked, self.kept), (3, []), 'two pages of three are not the whole list')

    def test_a_line_that_breaks_by_itself_is_otakus_own_matter(self):
        server = self.server(2)
        server.told = lambda: server.asked == 3 and server.lines[2].close()
        self.assertEqual(self.q.later(self.watch_list(server), monitor_factory=self.kodi.monitor)(), ['/page1', '/page2'])
        self.assertEqual(len(self.kept), 1)

    def test_kodi_closes_and_it_is_not_yet_this_service_s_turn(self):
        # Kodi stops its services one after another; that it closes is told to all of them at once, but only to a thread
        # that waits in a monitor of its own
        closes, turn, threads = threading.Event(), threading.Event(), []

        class Monitor(object):
            def __init__(self):
                self.thread, self.first = threading.current_thread(), not threads
                threads.append(self.thread)

            def waitForAbort(self, seconds):
                if not self.first and closes.wait(seconds) and threading.current_thread() is self.thread:
                    self.onNotification('xbmc', 'System.OnQuit', '{"exitcode":0}')
                return turn.is_set()

            def abortRequested(self):
                return turn.is_set()

            def onNotification(self, sender, method, data):
                pass
        server = self.server(0)
        with mock.patch.dict(sys.modules, {'xbmc': types.SimpleNamespace(Monitor=Monitor)}):
            took = self.closed_in_the_middle(server, self.calendar(server), 4, close=closes.set)
        self.assertLess(took, 3)
        self.assertEqual((server.asked, self.kept, turn.is_set()), (4, [], False))
        self.assertEqual(len(threads), 2, 'one for the wait before the work, one for the ear beside it')

    def test_two_works_share_the_door(self):
        server = self.server(100)
        for _ in range(2):
            self.assertEqual(len(self.q.later(self.calendar(server, 5), monitor_factory=self.kodi.monitor)()), 5)
            laid = getattr(self, 'laid', None) or (self.client.request, socket.socket.connect, ssl.SSLSocket.do_handshake)
            self.laid = laid
        self.assertEqual((self.client.request, socket.socket.connect, ssl.SSLSocket.do_handshake), self.laid,
                         'laid over Otaku once, not once for each work')

    def test_the_watcher_ends_with_the_work(self):
        before = threading.active_count()
        self.q.later(lambda: None, monitor_factory=self.kodi.monitor)()
        until = time.time() + 5
        while threading.active_count() > before and time.time() < until:
            time.sleep(0.05)
        self.assertLessEqual(threading.active_count(), before, 'nobody goes on waiting behind it')


class Patch(unittest.TestCase):
    def test_the_patch_is_optional_and_wraps_all_three_threads(self):
        config = {p['id']: p for p in load('patches_config').PATCH_CONFIG}
        patch = config['otaku_quiet_start']
        self.assertEqual((patch['addon_id'], patch['target_file'], patch['action']), ('plugin.video.otaku', 'service.py', 'prepend_before'))
        self.assertTrue(patch['optional'], 'an Otaku that changed never holds a fresh install up')
        for name in ('retry_pending_updates', 'prefetch_watchlist', 'prefetch_calendar'):
            self.assertIn('%s = otaku_quiet_start.later(%s)' % (name, name), patch['hook'])
        # Otaku 5.3.5's service: the anchor once, and the patched file still compiles
        service = ('import threading, time, xbmc\n'
                   'def retry_pending_updates(): pass\ndef prefetch_watchlist(): pass\ndef prefetch_calendar(): pass\n'
                   'if __name__ == "__main__":\n'
                   '    x = 1\n' + patch['anchor'] + '\n'
                   '    threading.Thread(target=prefetch_watchlist, daemon=True).start()\n')
        self.assertEqual(service.count(patch['anchor']), 1)
        compile(service.replace(patch['anchor'], patch['hook'] + patch['anchor']), 'service.py', 'exec')


if __name__ == '__main__':
    unittest.main()
