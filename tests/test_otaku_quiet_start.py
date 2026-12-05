"""Wizard 0.5.67: Otaku's start-up threads wait two minutes (patches/otaku_quiet_start.py).

5 Dec 2026, the owner and many viewers: Kodi froze right after it started. The log: Otaku's service had just begun its
calendar prefetch (132 requests) when Kodi's add-on update installed a new Otaku; Kodi stopped the service, waited on
the busy thread and "script didn't stop in 5 seconds - let's kill it" -- the freeze. QA Kodi with the patch: the
service stopped during the wait at once (one "waiting on thread", no kill).
"""
import importlib.util
import pathlib
import unittest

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
        return self.aborted


class Later(unittest.TestCase):
    def setUp(self):
        self.q = load('otaku_quiet_start')

    def test_it_runs_after_the_wait(self):
        calls, monitor = [], FakeMonitor(False)
        run = self.q.later(lambda *a, **k: calls.append((a, k)) or 'done', monitor_factory=lambda: monitor)
        self.assertEqual(run(1, x=2), 'done')
        self.assertEqual((calls, monitor.waited), ([((1,), {'x': 2})], [120]))

    def test_a_stop_during_the_wait_ends_it_at_once(self):
        calls, monitor = [], FakeMonitor(True)
        run = self.q.later(lambda: calls.append(1), monitor_factory=lambda: monitor)
        self.assertIsNone(run())
        self.assertEqual(calls, [], 'Kodi asked the service to stop: the prefetch never starts')

    def test_two_minutes(self):
        self.assertGreaterEqual(self.q.DELAY_S, 90)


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
