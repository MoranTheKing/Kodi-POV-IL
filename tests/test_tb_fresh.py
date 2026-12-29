"""A source that TorBox was handed a moment ago is asked for again, not thrown out (30 Dec 2026)."""
import importlib.util
import runpy
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

WIZARD = Path(__file__).resolve().parents[1] / 'plugin.program.kodipovilwizard'
PATCHES = WIZARD / 'resources/libs/patches'
FILES = {'id': 7, 'files': [{'id': 1, 'short_name': 'film.mkv', 'size': 9}]}
UNKNOWN = {}                    # what POV hands on of {"success": true, "error": "ITEM_NOT_FOUND", "data": {}}
# the two functions of plugin.video.pov 6.12.16, resources/lib/indexers/torbox_api.py
HOST = '''class TorBoxAPI:
	def user_folder(self, mediatype, request_id):
		path = '/v1/api/%s/mylist' % mediatype
		params = {'id': request_id}
		return self.api('get', path, params=params)

	def torrent_info(self, request_id, path='torrents'):
		path = '/v1/api/usenet/mylist' if 'usenet' in path else '/v1/api/torrents/mylist'
		params = {'id': request_id}
		return self.api('get', path, params=params)
'''


def engine():
    """The Wizard's patch engine, for one text at a time."""
    stubs = {'xbmc': types.SimpleNamespace(LOGDEBUG=0, LOGINFO=1, LOGWARNING=2, LOGERROR=3), 'xbmcaddon': types.SimpleNamespace(),
             'xbmcvfs': types.SimpleNamespace(translatePath=lambda path: '/nowhere/'),
             'resources.libs.common': types.SimpleNamespace(logging=types.SimpleNamespace(log=lambda *a, **k: None))}
    with mock.patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location('povil_engine_torbox', WIZARD / 'resources/libs/patch_engine.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module.PatchEngine.__new__(module.PatchEngine)


class Asked(unittest.TestCase):
    def setUp(self):
        self.now, self.pauses, self.lines, self.leaving = 100.0, [], [], False

        def wait(seconds):
            self.assertGreater(seconds, 0)              # (0 waits for ever in Kodi)
            self.pauses.append(seconds)
            self.now += seconds
            return self.leaving
        kodi = types.SimpleNamespace(LOGINFO=1, log=lambda text, level: self.lines.append(text),
                                     Monitor=lambda: types.SimpleNamespace(waitForAbort=wait))
        files = types.SimpleNamespace(translatePath=lambda path: str(PATCHES), exists=lambda path: True)
        for what in (mock.patch.dict(sys.modules, {'xbmc': kodi, 'xbmcvfs': files}), mock.patch.object(sys, 'path', list(sys.path))):
            what.start()
            self.addCleanup(what.stop)
        spec = importlib.util.spec_from_file_location('pov_tb_fresh', PATCHES / 'pov_tb_fresh.py')
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.m.time = types.SimpleNamespace(monotonic=lambda: self.now)     # (no other clock: that one may be set back)
        sys.modules['pov_tb_fresh'] = self.m            # (taken away again with the patch of sys.modules)

    def account(self, *answers, takes=0.3):
        """A TorBox that gives these answers one after the other, the last one for ever."""
        left, self.asked = list(answers), []

        def api(method, path, params=None):
            self.asked.append((method, path, params))
            self.now += takes
            return left.pop(0) if len(left) > 1 else left[0]
        return types.SimpleNamespace(api=api)

    def test_known_at_once_costs_one_question_past_the_copy(self):
        self.assertIs(self.m.info(self.account(FILES), '/v1/api/torrents/mylist', 7), FILES)
        self.assertEqual(self.asked, [('get', '/v1/api/torrents/mylist', {'id': 7, 'bypass_cache': 'true'})])
        self.assertEqual((self.pauses, self.lines), ([], []))

    def test_an_answer_without_files_is_asked_again(self):
        for empty in (UNKNOWN, {'id': 7, 'files': []}, {'id': 7, 'files': None}):
            with self.subTest(empty=empty):
                self.pauses, self.lines = [], []
                self.assertIs(self.m.info(self.account(empty, empty, FILES), '/v1/api/torrents/mylist', 7), FILES)
                self.assertEqual((len(self.asked), self.pauses), (3, [.5, .5]))
                self.assertIn('after 3 questions', self.lines[0])

    def test_a_source_that_stays_empty_is_given_up_after_six_seconds(self):
        began = self.now
        self.assertEqual(self.m.info(self.account(UNKNOWN), '/v1/api/torrents/mylist', 7), UNKNOWN)
        self.assertLessEqual(self.now - began, 6.5)
        self.assertGreaterEqual(len(self.asked), 6)
        self.assertIn('still knows no files', self.lines[0])

    def test_a_torbox_that_is_out_of_order_does_not_cost_six_seconds_a_source(self):
        began = self.now
        for _ in range(12):                                 # (as many as POV tries one after the other)
            self.m.info(self.account(UNKNOWN), '/v1/api/torrents/mylist', 7)
        self.assertLess(self.now - began, 30)
        self.assertIs(self.m.info(self.account(UNKNOWN, FILES), '/v1/api/torrents/mylist', 7), FILES)
        began = self.now                                    # it answers again: the whole patience is back
        self.m.info(self.account(UNKNOWN), '/v1/api/torrents/mylist', 7)
        self.assertGreater(self.now - began, 5)
        self.now += 61                                      # ... and so it is a minute later
        self.assertIs(self.m.info(self.account(*[UNKNOWN] * 6, FILES), '/v1/api/torrents/mylist', 7), FILES)

    def test_a_network_that_fails_is_not_asked_again(self):
        for answer in (None, 'Bad gateway'):
            self.assertIs(self.m.info(self.account(answer), '/v1/api/torrents/mylist', 7), answer)
            self.assertEqual(len(self.asked), 1)

    def test_a_kodi_that_closes_is_not_held_up(self):
        self.leaving = True
        self.m.info(self.account(UNKNOWN), '/v1/api/torrents/mylist', 7)
        self.assertEqual((len(self.asked), self.pauses), (1, [.5]))

    def test_povs_own_functions_ask_this_way(self):
        machine, text = engine(), HOST
        for patch in runpy.run_path(str(PATCHES / 'patches_config.py'))['PATCH_CONFIG']:
            if patch['id'] in ('pov_tb_new_item', 'pov_tb_new_folder'):
                text, changed, said = machine._apply_single_patch(text, dict(patch), '\n')
                self.assertEqual((changed, said), (True, 'applied'), patch['id'])
                self.assertEqual(machine._apply_single_patch(text, dict(patch), '\n')[2], 'skipped_current')
        space = {}
        exec(compile(text, 'torbox_api.py', 'exec'), space)
        for call, path in ((lambda a: a.torrent_info(7), 'torrents'), (lambda a: a.torrent_info(7, 'usenet'), 'usenet'),
                           (lambda a: a.user_folder('webdl', 7), 'webdl')):
            torbox = space['TorBoxAPI']()
            torbox.api = self.account(UNKNOWN, FILES).api
            self.assertIs(call(torbox), FILES)
            self.assertEqual({(q[1], q[2]['bypass_cache']) for q in self.asked}, {('/v1/api/%s/mylist' % path, 'true')})
        # a folder of the cloud may really be empty: a second of asking is enough there
        torbox.api, began = self.account(UNKNOWN).api, self.now
        torbox.user_folder('torrents', 7)
        self.assertLess(self.now - began, 1.7)
        self.assertEqual(self.m.gave_up, [None])            # ... and says nothing about the next source


if __name__ == '__main__':
    unittest.main()
