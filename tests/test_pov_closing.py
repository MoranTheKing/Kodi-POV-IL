"""POV's sync service ends when Kodi closes (patches/pov_closing.py; Wizard 0.5.124).

31 Dec 2026: a Kodi 22 that was closed while a trailer began stood without a window until it was ended by hand. POV's
waiting loop (`while player.isPlaying() or <screen saver> or <a list is being filled>: monitor.waitForAbort(10)`) never
asks whether Kodi closes."""
import importlib.util
import pathlib
import runpy
import sys
import textwrap
import threading
import time
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATCHES = ROOT / 'plugin.program.kodipovilwizard/resources/libs/patches'
# modules/entry.py of POV 6.12.16, what matters here
SERVICE = '''
def service(monitor):
	player = kodi_utils.xbmc_player()
@HOOK@
	while not monitor.abortRequested():
		while (
			player.isPlaying() or
			get_property('pov_pause_services') == 'true'
		):
			turns.append(1)
			if len(turns) > 500: raise AssertionError('it runs on')
			monitor.waitForAbort(10)
		asked.append(1)
		monitor.waitForAbort(30)
'''


class Monitor:
    def __init__(self):
        self.closing = threading.Event()

    def abortRequested(self):
        return self.closing.is_set()

    def waitForAbort(self, seconds):
        return self.closing.wait(min(seconds, .01))


class Closing(unittest.TestCase):
    def run_service(self, plays, paused):
        patch, = [p for p in runpy.run_path(str(PATCHES / 'patches_config.py'))['PATCH_CONFIG'] if p['id'] == 'pov_sync_closing']
        self.assertIn(patch['anchor'], SERVICE)
        turns, asked, failed, monitor = [], [], [], Monitor()
        player = types.SimpleNamespace(isPlaying=lambda: plays, getTime=lambda: 7)
        scope = dict(kodi_utils=types.SimpleNamespace(xbmc_player=lambda: player), get_property=lambda name: 'true' if paused else '',
                     turns=turns, asked=asked, logger=lambda *words: failed.append(words))
        exec(SERVICE.replace('@HOOK@', textwrap.indent(patch['hook'], '\t')), scope)

        def go():
            try:
                scope['service'](monitor)
            except AssertionError as error:
                failed.append(error)
        with mock.patch.dict(sys.modules, {'xbmcvfs': types.SimpleNamespace(translatePath=lambda path: str(PATCHES))}), mock.patch.object(sys, 'path', list(sys.path)):
            sys.modules.pop('pov_closing', None)
            thread = threading.Thread(target=go, daemon=True)
            thread.start()
            until = time.monotonic() + 10
            while not (turns or asked or failed) and time.monotonic() < until:
                time.sleep(.005)
            self.assertTrue(thread.is_alive())
            monitor.closing.set()
            thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(failed, [])
        return turns, asked

    def test_it_waits_as_before_and_ends_with_kodi(self):
        for plays, paused in ((True, False), (False, True), (True, True)):
            turns, asked = self.run_service(plays, paused)
            self.assertTrue(turns and not asked, (plays, paused))

    def test_nothing_plays(self):
        turns, asked = self.run_service(False, False)
        self.assertTrue(asked and not turns)

    def test_the_rest_of_the_player_is_kodi_s(self):
        spec = importlib.util.spec_from_file_location('povil_pov_closing_under_test', PATCHES / 'pov_closing.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        player = module.Player(types.SimpleNamespace(isPlaying=lambda: True, getTime=lambda: 7), Monitor())
        self.assertEqual((player.isPlaying(), player.getTime()), (True, 7))


if __name__ == '__main__':
    unittest.main()
