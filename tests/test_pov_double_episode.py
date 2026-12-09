"""Wizard 0.5.76: a file that holds two episodes, in POV's list of sources (patches/pov_double_episode.py).

A viewer, Dec 2026, Strike Back season 1: "episode 1 held 2 as well, 3 held 4, 5 held 6 ... the subtitles were not good
and most were doubles". Every Blu-ray release of that season names its files S01E01E02 / S01E01-E02 (the disc has three
feature-length episodes; TMDb, TVDB and TVmaze list six), and episode 2's sources list the same files -- from episode 1.
The names below are the files Torrentio listed for those episodes on 9 Dec 2026.
"""
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / 'plugin.program.kodipovilwizard/resources/libs/patches'


def load(name, modules=None):
    with mock.patch.dict(sys.modules, modules or {}):
        spec = importlib.util.spec_from_file_location('povil_%s_double_under_test' % name, PATCHES / ('%s.py' % name))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


de = load('pov_double_episode')

DOUBLES_1_2 = [
    'Strike Back S01E01E02 Iraq  (1080p x265 10bit FS90 Joy).mkv',
    'Strike.Back.S01E01-E02.1080p.BluRay.x265-KONTRAST.mp4',
    'Strike.Back.S01E01-E02.Episode.1.&.Episode.2.1080p.10bit.BluRay.AAC2.0.HEVC-Vyndros.mkv',
    'Strike.Back.S01e01e02.1080p.BluRay.AC3.x265-IPSO.mkv',
    'teneighty-strike.back.s01e01e02.mkv',
    'Strike Back S01E01E02 Chris Ryans Strike Back 1080p BluRay Dts-HDMa2 0 AVC-d3g.mkv',
    'Strike.Back7.S01E01E02.Iraq.PL.720p.BRRip.DD2.0.H.264-666.mkv',
    'Strike.Back.S01E01E02.720p.BluRay.x264.700MB-Pahe.in.mkv',
    'Strike Back S01E01-E02 480p BrRip.mkv',
    'strike.back.s01e01-e02.french.dvdrip.xvid-jmt-ZT.avi',
    'Contraataque 1x01 y 1x02 - Irak [HDiTunes][Cas][JB].avi',
    # the other styles a file of two episodes is named in (Sonarr: duplicate, range, prefixed range)
    'Show.S01E01.S01E02.720p.mkv', 'Show.S01E01-02.720p.mkv', 'Show S01E01 & E02.mkv', 'Show.S01E01+E02.mkv',
    'Show.1x01-02.avi', 'Show.1x01-1x02.avi', 'Show S01 E01 E02.mkv',
]
SINGLES_1 = [
    'Strike.Back.S01E01.MULTi.1080p.WEB-DL.H264-XuploaD.mkv',
    'Strike.Back.S01E01.720p.HDTV.x264.mkv',
    'Strike Back S01E01 Iraq Part 1.mkv',
    'Strike.Back.S01E01.Mini.720p.HDTV.DD5.1.x264-ITSat.mkv',
    'Strike.Back.2010.S01.E01.HDTV.XviD-BiA.avi',
    'strike.back.s01e01.iraq.part.one.hdtvrip.rus.eng.avi',
    'Strike Back - S01E01.avi',
    # what must never read as a second episode
    'Show.S01E01.2160p.WEB.mkv', 'Show.S01E01-2160p.mkv', 'Show.S01E01-720p.mkv', 'Show.S01E01.10bit.x265.mkv',
    'Show.S01E01-10bit.mkv', 'Show.S01E01.E-AC3.5.1.mkv', 'Show.S01E01.Eng.Sub.mkv', 'Show.S01E01.2.Broke.Girls.mkv',
    'Show.S01E01.1920x1080.mkv', 'Show.S01E01-2HD.mkv', 'Show.S01E01.x264-E02GROUP.mkv',
    'Show.S01E01E01.mkv', 'Strike_Back_2010 - S01 - E04 - Zimbabwe_Part_Two_HDTV_360p.mkv',
    # Sonarr / Plex: the title after " - " may start with a number (the reviewer)
    'Show - S01E01 - 2 Broke Girls Reunion.mkv', 'Show S01E05 - 7 Days Later.mkv', 'Show - 1x05 - 6 Feet Under.mkv',
]


class Span(unittest.TestCase):
    def test_the_files_of_two_episodes(self):
        for name in DOUBLES_1_2:
            self.assertEqual(de.span(name, 1), (1, 2), name)

    def test_single_episodes_and_what_only_looks_like_a_second_one(self):
        for name in SINGLES_1:
            self.assertIsNone(de.span(name, 1), name)

    def test_three_episodes_in_a_row_and_no_more(self):
        self.assertEqual(de.span('Show.S02E04E05E06.mkv', 2), (4, 6))
        self.assertEqual(de.span('Show.S02E04-06.mkv', 2), (4, 6))
        self.assertEqual(de.span('Show.S02E04-E06.mkv', 2), (4, 6))
        # a range of four or more in one name is a pack's, not a two-parter's
        self.assertIsNone(de.span('Show.S02E01-E08.1080p', 2))
        self.assertIsNone(de.span('Show.S02E01-08.1080p', 2))

    def test_another_season(self):
        self.assertIsNone(de.span('Strike.Back.S01E01-E02.1080p.mkv', 2))
        self.assertIsNone(de.span('Show.S01E01-S02E02.mkv', 1))
        self.assertIsNone(de.span('Show.2x01-02.avi', 1))
        self.assertEqual(de.span('Friends.S06E15.S06E16.DVDrip.XviD-SAiNTS.avi', 6), (15, 16))
        self.assertEqual(de.span('Friends - [6x15-16] - The One That Could Have Been.mkv', 6), (15, 16))

    def test_nothing_to_read(self):
        for value in (None, '', 'Strike.Back.Season.1.1080p', 12):
            self.assertIsNone(de.span(value, 1))
        self.assertIsNone(de.span('Show.S01E01E02.mkv', 'x'))


class FileName(unittest.TestCase):
    def test_aiostreams_file_name_wins(self):
        item = {'name': 'Strike.Back.S01.1080p.BluRay.x265-KONTRAST', 'package': 'season',
                'povil_file': 'Strike.Back.S01E01-E02.1080p.BluRay.x265-KONTRAST.mp4'}
        self.assertEqual(de.rank(item, 1, 2), (2, (1, 2)))

    def test_a_packs_name_says_nothing_about_its_files(self):
        # a premiere's three episodes in one torrent, each its own file: CocoScrapers' season pack
        pack = {'name': 'Shrinking.S03E01-E03.1080p.ATVP.WEB-DL', 'package': 'season', 'episode_start': 1, 'episode_end': 3}
        self.assertEqual(de.rank(pack, 3, 2), (0, None))
        self.assertEqual(de.rank(dict(pack, package='show'), 3, 1), (0, None))

    def test_a_single_files_name(self):
        for package in (None, 'false', False, ''):
            item = {'name': 'Strike.Back.S01E01E02.720p.BluRay.x264.700MB-Pahe.in.mkv'}
            if package is not None:
                item['package'] = package
            self.assertEqual(de.rank(item, 1, 1), (1, (1, 2)), package)

    def test_outside_the_files_episodes(self):
        item = {'name': 'Strike.Back.S01E01E02.mkv'}
        self.assertEqual(de.rank(item, 1, 3), (0, None))


def src(name, quality, size, **more):
    return dict({'name': name, 'display_name': name, 'quality': quality, 'size': size, 'extraInfo': 'AVC | MKV',
                 'scrape_provider': 'external'}, **more)


def pov(season=1, episode=1, **more):
    return types.SimpleNamespace(**dict({'season': season, 'episode': episode, 'custom_season': None,
                                         'custom_episode': None, 'background': False}, **more))


class Order(unittest.TestCase):
    def episode_1(self):
        return [
            src('Strike Back S01E01E02 Chris Ryans Strike Back 1080p BluRay x264-OFT', '1080p', 3.69),
            src('Strike.Back.S01E01-E02.1080p.BluRay.x265-KONTRAST', '1080p', 1.67, povil_file='Strike.Back.S01E01-E02.1080p.BluRay.x265-KONTRAST.mp4', package='season'),
            src('Strike.Back.S01E01.MULTi.1080p.WEB-DL.H264-XuploaD', '1080p', 1.48),
            src('Strike.Back.S01E01E02.720p.BluRay.x264.700MB-Pahe.in', '720p', 0.70),
            src('Strike.Back.S01E01.720p.HDTV.x264', '720p', 1.09),
            src('Strike.Back.S01E01-E02.BDRip.x264-ION10', 'SD', 0.85, povil_file='Strike.Back.S01E01-E02.BDRip.x264-ION10.mp4', package='season'),
            src('Strike.Back.S01E01.HDTV.XviD-BiA', 'SD', 0.35),
        ]

    def names(self, results):
        return [r['name'][:40] for r in results]

    def test_episode_1_single_episodes_first(self):
        results = self.episode_1()
        before = list(results)
        de.order(pov(1, 1), results)
        self.assertEqual(self.names(results), self.names([before[i] for i in (2, 4, 0, 1, 3, 6, 5)]))
        # an SD double still goes after the SD single episodes, and nothing is lost
        self.assertEqual(sorted(map(id, results)), sorted(map(id, before)))
        self.assertEqual(results[2]['povil_double'], 1)
        self.assertEqual(results[2]['extraInfo'], '[B]E01-E02[/B] | AVC | MKV')
        self.assertNotIn('povil_double', results[0])

    def test_episode_2_the_files_from_episode_1_go_last(self):
        results = [
            src('Strike Back S01E01E02 Chris Ryans Strike Back 1080p BluRay x264-OFT', '1080p', 3.69),
            src('Strike.Back.S01E02.MULTi.1080p.WEB-DL.H264-XuploaD', '1080p', 1.45),
            src('Strike.Back.S01E01E02.720p.BluRay.x264.700MB-Pahe.in', '720p', 0.70),
            src('Strike.Back.S01E02.720p.HDTV.x264', '720p', 1.09),
        ]
        before = list(results)
        de.order(pov(1, 2), results)
        self.assertEqual(self.names(results), self.names([before[i] for i in (1, 3, 0, 2)]))
        self.assertEqual([r.get('povil_double', 0) for r in results], [0, 0, 2, 2])

    def test_a_double_better_than_every_single_goes_first(self):
        # only SD single episodes: a 1080p file of two episodes is worth more than they are
        results = [src('Show.S01E01.XviD', 'SD', 0.3), src('Show.S01E01E02.1080p.BluRay', '1080p', 3.0)]
        de.order(pov(1, 1), results)
        self.assertEqual(results[0]['name'], 'Show.S01E01E02.1080p.BluRay')
        # ... and a 4K one goes after the 720p single episodes
        results = [src('Show.S01E01E02.2160p.UHD', '4K', 20.0), src('Show.S01E01.1080p', '1080p', 2.0),
                   src('Show.S01E01.720p', '720p', 1.0), src('Show.S01E01.XviD', 'SD', 0.3)]
        de.order(pov(1, 1), results)
        self.assertEqual([r['name'] for r in results],
                         ['Show.S01E01.1080p', 'Show.S01E01.720p', 'Show.S01E01E02.2160p.UHD', 'Show.S01E01.XviD'])

    def test_when_the_doubles_are_all_there_is(self):
        results = [src('Show.S01E01E02.1080p', '1080p', 3.0), src('Show.S01E01-E02.720p', '720p', 1.0)]
        de.order(pov(1, 2), results)
        self.assertEqual([r['name'] for r in results], ['Show.S01E01E02.1080p', 'Show.S01E01-E02.720p'])

    def test_nothing_changes_without_a_double(self):
        results = [src('Show.S01E01.720p', '720p', 1.0), src('Show.S01E01.1080p', '1080p', 2.0),
                   src('Show.S01E01-E08.1080p.Pack', '1080p', 9.0, package='season', episode_start=1, episode_end=8)]
        copy = [dict(r) for r in results]
        de.order(pov(1, 1), results)
        self.assertEqual(results, copy)

    def test_a_movie_a_background_scrape_no_results(self):
        results = [src('Film.2010.1080p', '1080p', 8.0), src('Show.S01E01E02.1080p', '1080p', 3.0)]
        copy = [dict(r) for r in results]
        de.order(pov('', ''), results)
        de.order(pov(1, 1, background=True), results)
        self.assertEqual(results, copy)
        de.order(pov(1, 1), [])

    def test_the_release_numbers_of_the_episode_order_table(self):
        # TMDb's episode 15 of season 6 searched as the files' 6x16 (pov_episode_order.apply sets custom numbers)
        results = [src('Friends.S06E15.S06E16.DVDrip.XviD-SAiNTS', 'SD', 0.7), src('Friends.S06E16.DVDrip', 'SD', 0.35)]
        de.order(pov(6, 15, custom_season=6, custom_episode=16), results)
        self.assertEqual([r.get('povil_double', 0) for r in results], [0, 2])

    def test_the_label_once(self):
        item = src('Show.S01E01E02.1080p', '1080p', 3.0, extraInfo='')
        de.order(pov(1, 1), [item])
        de.order(pov(1, 1), [item])
        self.assertEqual(item['extraInfo'], '[B]E01-E02[/B]')

    def test_a_broken_source_breaks_nothing(self):
        results = [src('Show.S01E01E02.1080p', '1080p', 3.0), None, src('Show.S01E01.720p', '720p', 1.0)]
        copy = list(results)
        de.order(pov(1, 1), results)
        self.assertEqual(results, copy)


class QualityWindow(unittest.TestCase):
    """pov_source_quality_v2: the list window sorts again (quality, then size) -- and keeps the doubles' places."""

    def run_window(self, results):
        source_utils = types.ModuleType('modules.source_utils')
        source_utils.get_release_quality = lambda name: 'SD'
        modules = types.ModuleType('modules')
        modules.source_utils = source_utils
        xbmc = types.SimpleNamespace(LOGWARNING=2, log=lambda *a, **k: None)
        stubs = {'xbmc': xbmc, 'modules': modules, 'modules.source_utils': source_utils, 'pov_double_episode': de}
        window = load('pov_source_quality_v2', stubs)
        owner = types.SimpleNamespace(results=results)
        with mock.patch.dict(sys.modules, stubs):
            window.run({'self': owner})
        return owner.results

    def test_doubles_keep_their_places(self):
        results = Order().episode_1()
        de.order(pov(1, 1), results)
        results.insert(3, dict(src('Pinned.S01E01E02.1080p', '1080p', 0.1), _pin_top=True, povil_double=2))
        shown = [r['name'] for r in self.run_window(list(results))]
        self.assertEqual(shown, ['Pinned.S01E01E02.1080p',
                                 'Strike.Back.S01E01.MULTi.1080p.WEB-DL.H264-XuploaD',
                                 'Strike.Back.S01E01.720p.HDTV.x264',
                                 'Strike Back S01E01E02 Chris Ryans Strike Back 1080p BluRay x264-OFT',
                                 'Strike.Back.S01E01-E02.1080p.BluRay.x265-KONTRAST',
                                 'Strike.Back.S01E01E02.720p.BluRay.x264.700MB-Pahe.in',
                                 'Strike.Back.S01E01.HDTV.XviD-BiA',
                                 'Strike.Back.S01E01-E02.BDRip.x264-ION10'])

    def test_every_other_source_as_before(self):
        results = [src('a', '720p', 1.0), src('b', '4K', 9.0), src('c', '1080p', 2.0), src('d', '1080p', 4.0),
                   dict(src('e', 'SD', 0.1), _pin_top=True)]
        self.assertEqual([r['name'] for r in self.run_window(results)], ['e', 'b', 'd', 'c', 'a'])

    def test_episode_2_files_from_episode_1_last(self):
        results = [src('Show.S01E01E02.2160p', '4K', 20.0), src('Show.S01E02.720p', '720p', 1.0)]
        de.order(pov(1, 2), results)
        self.assertEqual([r['name'] for r in self.run_window(results)], ['Show.S01E02.720p', 'Show.S01E01E02.2160p'])

    def test_without_the_module_the_window_sorts_as_it_did(self):
        results = [src('a', '720p', 1.0), dict(src('b', '1080p', 2.0), povil_double=2)]
        source_utils = types.ModuleType('modules.source_utils')
        source_utils.get_release_quality = lambda name: 'SD'
        modules = types.ModuleType('modules')
        modules.source_utils = source_utils
        xbmc = types.SimpleNamespace(LOGWARNING=2, log=lambda *a, **k: None)
        broken = types.ModuleType('pov_double_episode')  # an older Wizard's module without sort_key
        stubs = {'xbmc': xbmc, 'modules': modules, 'modules.source_utils': source_utils, 'pov_double_episode': broken}
        window = load('pov_source_quality_v2', stubs)
        owner = types.SimpleNamespace(results=results)
        with mock.patch.dict(sys.modules, stubs):
            window.run({'self': owner})
        self.assertEqual([r['name'] for r in owner.results], ['b', 'a'])


class Remembered(unittest.TestCase):
    def remember(self):
        xbmc = types.SimpleNamespace(LOGINFO=1, LOGWARNING=2, LOGERROR=3, log=lambda *a, **k: None)
        xbmcgui = types.SimpleNamespace(Window=lambda _id: types.SimpleNamespace(setProperty=lambda *a: None))
        xbmcaddon = types.SimpleNamespace(Addon=lambda _id=None: types.SimpleNamespace(
            getSetting=lambda key: 'true' if key == 'pov_remember_source' else ''))
        xbmcvfs = types.SimpleNamespace(translatePath=lambda path: '')
        return load('pov_source_remember', {'xbmc': xbmc, 'xbmcgui': xbmcgui, 'xbmcaddon': xbmcaddon, 'xbmcvfs': xbmcvfs})

    def test_a_file_from_the_episode_before_is_not_pinned(self):
        module = self.remember()
        played = {'name': 'Strike.Back.S01E01E02.720p', 'hash': 'abc', 'quality': '720p', 'scrape_provider': 'external'}
        module._get_record = lambda _s: played
        results = [src('Strike.Back.S01E02.720p.HDTV', '720p', 1.0, hash='fff'), dict(src(played['name'], '720p', 0.7), hash='abc')]
        de.order(pov(1, 2), results)
        self.assertFalse(module.run_reorder(pov(1, 2, tmdb_id=32573), results))
        self.assertEqual(results[0]['hash'], 'fff')
        self.assertNotIn('_pin_top', results[1])
        # the same file asked for as episode 1 (it starts there) is pinned as before
        results = [src('Strike.Back.S01E01.720p.HDTV', '720p', 1.0, hash='fff'), dict(src(played['name'], '720p', 0.7), hash='abc')]
        de.order(pov(1, 1), results)
        self.assertTrue(module.run_reorder(pov(1, 1, tmdb_id=32573), results))
        self.assertEqual(results[0]['hash'], 'abc')


def config():
    return {p['id']: p for p in load('patches_config').PATCH_CONFIG}


def engine():
    xbmc = types.ModuleType('xbmc')
    xbmc.LOGDEBUG, xbmc.LOGINFO, xbmc.LOGWARNING, xbmc.LOGERROR = range(4)
    xbmcaddon = types.ModuleType('xbmcaddon')
    xbmcaddon.Addon = lambda: types.SimpleNamespace(getSetting=lambda _key: '')
    xbmcvfs = types.ModuleType('xbmcvfs')
    xbmcvfs.translatePath = lambda value: value
    logging = types.ModuleType('resources.libs.common.logging')
    logging.log = lambda *_a, **_k: None
    common = types.ModuleType('resources.libs.common')
    common.logging = logging
    stubs = {'xbmc': xbmc, 'xbmcaddon': xbmcaddon, 'xbmcvfs': xbmcvfs, 'resources': types.ModuleType('resources'),
             'resources.libs': types.ModuleType('resources.libs'), 'resources.libs.common': common,
             'resources.libs.common.logging': logging}
    with mock.patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location('povil_engine_double', PATCHES.parent / 'patch_engine.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module.PatchEngine([])


# POV 6.12.04 and 6.12.06: modules/sources.py's play_source, debrids/aiostreams.py's source (both unchanged between them)
PLAY_SOURCE = '''class Sources:
\tdef play_source(self, results):
\t\tif self.background: self.pov_background_url = bool(results)
\t\telif self.autoplay: return self.play_file(results)
\t\telse: return self.display_results(results)
'''
AIOSTREAMS = '''def results(scrape_results):
\tsources = []
\tsources_append = sources.append
\tfor item in scrape_results:
\t\titem_get = item.get
\t\tindexer = item_get('indexer') or ''
\t\tsources_append({
\t\t\t'debrid': 'torbox',
\t\t\t'tracker': indexer.lower()
\t\t})
\treturn sources
'''


class Hooks(unittest.TestCase):
    def apply(self, text, pid):
        patch = dict(config()[pid])
        self.assertTrue(patch['optional'])
        out, changed, status = engine()._apply_single_patch(text, patch, '\n')
        self.assertEqual(status, 'applied')
        compile(out, pid, 'exec')
        return out

    def test_play_source_orders_before_the_list_and_autoplay(self):
        out = self.apply(PLAY_SOURCE, 'pov_double_episode_order')
        self.assertLess(out.index('pov_double_episode.order(self, results)'), out.index('if self.background:'))
        calls = []
        fake = types.SimpleNamespace(order=lambda source, results: calls.append(results) or results.reverse())
        xbmcvfs = types.SimpleNamespace(translatePath=lambda value: '')
        scope = {}
        with mock.patch.dict(sys.modules, {'pov_double_episode': fake, 'xbmcvfs': xbmcvfs}), \
                mock.patch.object(sys, 'path', list(sys.path)):
            exec(out, scope)
            played = []
            owner = types.SimpleNamespace(background=False, autoplay=True, play_file=lambda r: played.append(list(r)))
            scope['Sources'].play_source(owner, [1, 2])
        self.assertEqual(played, [[2, 1]])
        # a Wizard module that fails leaves POV as it was
        with mock.patch.dict(sys.modules, {'pov_double_episode': types.SimpleNamespace(), 'xbmcvfs': xbmcvfs}), \
                mock.patch.object(sys, 'path', list(sys.path)):
            played.clear()
            scope['Sources'].play_source(owner, [1, 2])
        self.assertEqual(played, [[1, 2]])

    def test_aiostreams_keeps_the_file_name(self):
        out = self.apply(AIOSTREAMS, 'pov_double_episode_file')
        scope = {}
        exec(out, scope)
        got = scope['results']([{'indexer': 'X', 'filename': 'Strike.Back.S01E01-E02.mkv'}, {'indexer': 'Y'}])
        self.assertEqual([g['povil_file'] for g in got], ['Strike.Back.S01E01-E02.mkv', ''])
        self.assertEqual(got[0]['tracker'], 'x')


if __name__ == '__main__':
    unittest.main()
