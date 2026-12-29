"""Subtitles on Kodi 22 (MoranSubs 0.3.138): their height after a film was opened over another one, the language code of the
file's own Hebrew track, and the made-up release name that outlived its film."""

import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import test_autosub_playback_switch as switch


LIB = Path(__file__).resolve().parents[1] / 'service.subtitles.kodipovilai/resources/lib'


def load(name, **modules):
    spec = importlib.util.spec_from_file_location('kodi22_subtitles_' + name, LIB / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module


def package(**inside):
    lib = types.ModuleType('resources.lib')
    out = {'resources': types.ModuleType('resources'), 'resources.lib': lib}
    out['resources'].lib = lib
    for name, module in inside.items():
        setattr(lib, name, module)
        out['resources.lib.' + name] = module
    return out


class TheFilesOwnHebrew(unittest.TestCase):
    def test_every_way_kodi_names_it(self):
        is_own = load('autosub_service')._is_own_hebrew
        for name in ('heb', 'he', 'HE', 'he-IL', 'he_IL', 'he-Hebr-IL', 'iw', 'Hebrew', ' hebrew '):
            self.assertTrue(is_own(name), name)
        # another language, nothing, and a file somebody loaded beside the film
        for name in ('', None, 'en', 'eng', 'her', 'hr', 'heb (External)', 'he (חיצוני)', 'release.he (חיצוני)', 'he-x-forced'):
            self.assertFalse(is_own(name), name)

    def played(self, streams):
        """One automatic run over a film with these streams: what was chosen on the player, and whether a search ran."""
        current, chosen, searched = {'file': 'film-a.mkv', 'link': '', 'token': 0}, [], []
        case = switch.PlaybackSwitchTests('test_new_film_runs_while_previous_translation_is_waiting')
        modules = case.modules(current, [], lambda link, info, **k: link + '.srt', streams=lambda: list(streams))
        player = modules['xbmc'].Player
        player.setSubtitleStream = lambda self, i: chosen.append(i)
        player.showSubtitles = lambda self, on: chosen.append(on)
        modules['resources.lib.kodi_utils'].set_subtitle_sync_status = lambda *a, **k: None
        find = modules['resources.lib.translate'].list_candidates
        modules['resources.lib.translate'].list_candidates = lambda *a, **k: searched.append(1) or find(*a, **k)
        with patch.dict(sys.modules, modules):
            case.service().autosub_on_play()
        return chosen, bool(searched)

    def test_it_is_chosen_at_once_on_both(self):
        self.assertEqual(self.played(['eng', 'heb']), ([1, True], False))           # Kodi 21
        self.assertEqual(self.played(['en', 'he', 'he']), ([1, True], False))       # Kodi 22
        self.assertEqual(self.played(['en', 'fr']), ([], True))


class TheirPlace(unittest.TestCase):
    """What onAVStarted does to Kodi's settings."""
    NAME = 'subtitles.pauseonsearch'

    def started(self, major=22, was=True, takes=lambda n: True, trailer=False):
        asked, began = [], []
        kodi = types.ModuleType('resources.lib.kodi_utils')
        kodi.kodi_major = lambda: major
        kodi._read_kodi_setting_value = lambda name: asked.append(('read', name)) or was
        kodi.set_kodi_setting = lambda name, value: asked.append((name, value)) or takes(len(asked) - 1)
        kodi.get_bool = lambda name, default=False: True
        kodi.log = lambda *a, **k: asked.append('log')
        xbmc, gui = types.ModuleType('xbmc'), types.ModuleType('xbmcgui')

        class Player:
            def getPlayingFile(self):
                return 'x.mkv'
        xbmc.Player = Player
        gui.Window = lambda n: types.SimpleNamespace(getProperty=lambda name: 'x.mkv' if trailer else '')
        with patch.dict(sys.modules, dict(package(kodi_utils=kodi), xbmc=xbmc, xbmcgui=gui)):
            module = load('autosub_service', xbmc=xbmc)
            module.threading = types.SimpleNamespace(
                Thread=lambda target, daemon: types.SimpleNamespace(start=lambda: began.append((target.__name__, len(asked)))))
            module.AutoSubPlayer().onAVStarted()
        return asked, began

    def test_kodi_22_works_it_out_again(self):
        for was in (True, False):
            asked, began = self.started(was=was)
            self.assertEqual(asked, [('read', self.NAME), (self.NAME, not was), (self.NAME, was)])
            self.assertEqual([name for name, after in began], ['snapshot_on_play', 'autosub_on_play'])
            self.assertEqual({after for name, after in began}, {3})             # (before anything that takes time)

    def test_a_trailer_has_subtitles_too(self):
        asked, began = self.started(trailer=True)
        self.assertEqual((len(asked), began), (3, []))

    def test_kodi_21_does_it_itself(self):
        asked, began = self.started(major=21)
        self.assertEqual((asked, len(began)), ([], 2))

    def test_a_setting_that_cannot_be_read_is_left_alone(self):
        for was in (None, 'true', 1):
            self.assertEqual(self.started(was=was)[0], [('read', self.NAME)])

    def test_the_viewers_own_value_comes_back(self):
        # the change was refused: written back all the same; the way back was refused twice: asked for again
        self.assertEqual(self.started(takes=lambda n: n != 1)[0][1:], [(self.NAME, False), (self.NAME, True)])
        self.assertEqual(self.started(takes=lambda n: n not in (2, 3))[0][1:], [(self.NAME, False)] + [(self.NAME, True)] * 3)
        self.assertEqual(self.started(takes=lambda n: n < 2)[0][1:], [(self.NAME, False)] + [(self.NAME, True)] * 3 + ['log'])

        def breaks(n):
            if n == 1:
                raise RuntimeError('Kodi is closing')
            return True
        asked, began = self.started(takes=breaks)
        self.assertEqual((asked[1:], len(began)), ([(self.NAME, False), (self.NAME, True), 'log'], 2))


class KodisOwnSettings(unittest.TestCase):
    def kodi(self, answer=None, version='22.0-RC2 (21.90.902) Git:20261109'):
        asked = []

        def rpc(text):
            asked.append(json.loads(text))
            if isinstance(answer, Exception):
                raise answer
            return json.dumps(answer)
        module = load('kodi_utils')
        module.KODI_AVAILABLE = True
        module.xbmc = types.SimpleNamespace(executeJSONRPC=rpc, getInfoLabel=lambda name: {'System.BuildVersion': version}[name])
        return module, asked

    def test_writing_one(self):
        module, asked = self.kodi({'id': 1, 'jsonrpc': '2.0', 'result': True})
        self.assertIs(module.set_kodi_setting('subtitles.pauseonsearch', False), True)
        self.assertEqual((asked[0]['method'], asked[0]['params']),
                         ('Settings.SetSettingValue', {'setting': 'subtitles.pauseonsearch', 'value': False}))
        for answer in ({'result': False}, {'error': {'code': -32602}}, RuntimeError('no')):
            self.assertIs(self.kodi(answer)[0].set_kodi_setting('x', 1), False)
        module.KODI_AVAILABLE = False
        self.assertIs(module.set_kodi_setting('x', 1), False)

    def test_which_kodi_it_is(self):
        for text, major in (('22.0-RC2 (21.90.902) Git:20261109', 22), ('21.3 (21.3.0) Git:20251031', 21), ('23.0', 23), ('', 21), ('Omega', 21)):
            self.assertEqual(self.kodi(version=text)[0].kodi_major(), major, text)


class MadeUpNames(unittest.TestCase):
    """Window(home).Property(subs.player_filename) and its sister: the release name subtitles are matched by."""

    def setUp(self):
        self.props, self.labels = {}, {}
        window = types.SimpleNamespace(
            getProperty=lambda name: self.props.get(name, ''), setProperty=self.props.__setitem__,
            clearProperty=lambda name: self.props.pop(name, None))
        xbmc, gui = types.ModuleType('xbmc'), types.ModuleType('xbmcgui')
        gui.Window = lambda n: window
        xbmc.Player = type('Player', (), {'getPlayingFile': lambda player: self.file})
        xbmc.getInfoLabel = lambda name: self.labels.get(name, '')
        self.publisher = load('subs_filename_publisher', xbmc=xbmc, xbmcgui=gui).SubsFilenamePublisher()

    def plays(self, title, file, quality='1080', **props):
        self.props.update(props)                                    # (what POV and Umbrella write right before they play)
        self.file = file
        self.publisher.onPlayBackStarted()                          # Kodi's labels are still those of the film before
        self.labels = {'VideoPlayer.Title': title, 'VideoPlayer.Year': '2026', 'VideoPlayer.VideoResolution': quality}
        self.publisher.onAVStarted()
        return self.props.get('subs.player_filename'), self.props.get('pov_picked_source_name'), self.props.get('pov_picked_source_url')

    def test_the_next_film_gets_a_name_of_its_own(self):
        one, two = 'First.Film.2026.1080p.mkv', 'Second.Film.2026.720p.mkv'
        self.assertEqual(self.plays('First Film', 'a'), (one, one, 'a'))
        self.assertEqual(self.plays('First Film', 'a'), (one, one, 'a'))        # (Kodi says it again for the same playback)
        self.assertEqual(self.plays('Second Film', 'b', '720'), (two, two, 'b'))
        self.assertEqual(self.plays('First Film', 'c'), (one, one, 'c'))

    def test_a_film_without_a_name_does_not_keep_the_old_one(self):
        self.plays('First Film', 'a')
        self.assertEqual(self.plays('', 'b'), (None, None, None))
        self.assertNotIn('moransubs.made_up_name', self.props)

    def test_the_name_of_the_picked_source_stays(self):
        self.plays('A trailer', 't')
        picked = {'pov_picked_source_name': 'Film.2026.1080p.WEB-DL-GRP', 'subs.player_filename': 'Film.2026.1080p.WEB-DL-GRP'}
        name = picked['subs.player_filename']
        self.assertEqual(self.plays('Film', 'a', **picked)[:2], (name, name))
        self.assertEqual(self.plays('Film', 'a')[:2], (name, name))
        self.assertNotIn('moransubs.made_up_name', self.props)

    def test_a_name_that_another_addon_gave_is_none_of_ours(self):
        other = {'subs.player_filename': 'Other.2025.720p.HDTV-X'}
        self.plays('First Film', 'a')
        self.assertEqual(self.plays('Other', 'b', **other)[:2], ('Other.2025.720p.HDTV-X',) * 2)
        self.assertNotIn('moransubs.made_up_name', self.props)


if __name__ == '__main__':
    unittest.main()
