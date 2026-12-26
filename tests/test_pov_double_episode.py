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
NO_TABLE = types.SimpleNamespace(release=lambda tmdb_id, season, episode: None)


def table(entries=None):
    """pov_episode_order as stamp() imports it: release numbers for {(season, episode)} only."""
    entries = entries or {}
    order = types.SimpleNamespace(release=lambda tmdb_id, season, episode: entries.get((int(season), int(episode))))
    return mock.patch.dict(sys.modules, {'pov_episode_order': order})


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

    def test_a_pack_named_like_a_video_file_is_that_file(self):
        # Wizard 0.5.81, QA in Umbrella: Comet lists a torrent of one file as a pack of its episodes
        one = {'name': 'Strike.Back.S01E01-E02.1080p.BluRay.x264.rus.eng.mkv', 'package': 'season'}
        self.assertEqual((de.rank(one, 1, 1), de.rank(one, 1, 2)), ((1, (1, 2)), (2, (1, 2))))
        self.assertEqual(de.rank(dict(one, name='Strike.Back.S01E01-E02.1080p.BluRay.x264-QA'), 1, 2), (0, None))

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


# ---------------------------------------------------------------------------------------------------------------------
# Wizard 0.5.77: the episode's own part of the file

def meta_for(episode, season=1, **more):
    return dict({'mediatype': 'episode', 'season': season, 'episode': episode, 'duration': 2700,
                 'search_info': {'season': season, 'episode': episode}}, **more)


class LinkAndStamp(unittest.TestCase):
    def test_link_name(self):
        self.assertEqual(de.link_name('https://dl.example/d/ABC123/Strike.Back.S01E01-E02.1080p.BluRay.mkv'),
                         'Strike.Back.S01E01-E02.1080p.BluRay.mkv')
        self.assertEqual(de.link_name('https://x.example/file/Strike%20Back%20S01E01E02.mp4|User-Agent=x'),
                         'Strike Back S01E01E02.mp4')
        self.assertEqual(de.link_name(r'C:\media\Strike.Back.S01E01E02.mkv'), 'Strike.Back.S01E01E02.mkv')
        for value in ('https://x.example/resolve?id=5', 'https://x.example/d/ABC/', None, ''):
            self.assertEqual(de.link_name(value), '', value)

    def test_the_sources_mark(self):
        meta = meta_for(2)
        with table():
            de.stamp(meta, {'name': 'whatever', 'povil_span': [1, 2]}, 'https://x.example/d/1/file.mkv')
        self.assertEqual(meta[de.META], {'first': 1, 'last': 2, 'episode': 2, 'season': 1, 'runtime': 0,
                                         'follow': True})

    def test_a_pack_resolved_to_a_double_file(self):
        # CocoScrapers' "S01E01-E02" range pack: the pack's name was not read, the resolved file's is
        meta = meta_for(1)
        with table():
            de.stamp(meta, {'name': 'Strike.Back.S01E01-E02.1080p', 'package': 'season'},
                     'https://x.example/d/1/Strike.Back.S01E01-E02.1080p.BluRay.x265-KONTRAST.mp4')
        self.assertEqual(meta[de.META], {'first': 1, 'last': 2, 'episode': 1, 'season': 1, 'runtime': 0,
                                         'follow': True})

    def test_a_single_file_drops_an_earlier_stamp(self):
        meta = meta_for(2, **{de.META: {'first': 1, 'last': 2, 'episode': 2}})
        de.stamp(meta, {'name': 'Strike.Back.S01E02.720p.HDTV.x264'}, 'https://x.example/d/1/Strike.Back.S01E02.mkv')
        self.assertNotIn(de.META, meta)

    def test_a_movie_or_another_episode(self):
        movie = {'mediatype': 'movie', 'search_info': {'season': '', 'episode': ''}}
        de.stamp(movie, {'name': 'Film.S01E01E02.mkv'}, None)
        self.assertNotIn(de.META, movie)
        meta = meta_for(3)
        de.stamp(meta, {'name': 'Show.S01E01E02.mkv'}, None)
        self.assertNotIn(de.META, meta)

    def test_the_release_numbers_are_the_searched_ones(self):
        # pov_episode_order: TMDb's S06E15 part 2 is searched (and named in files) as S06E16
        meta = meta_for(15, season=6)
        meta['search_info'] = {'season': 6, 'episode': 16}
        with table():
            de.stamp(meta, {'name': 'Friends.S06E15.S06E16.DVDrip.XviD-SAiNTS'}, None)
        # Wizard 0.5.80: a part of this file is not one TMDb episode -- the player never follows it
        self.assertEqual(meta[de.META], {'first': 15, 'last': 16, 'episode': 16, 'season': 6, 'runtime': 0,
                                         'follow': False})


class Start(unittest.TestCase):
    def test_a_later_part_starts_just_before_the_middle(self):
        meta = meta_for(2, **{de.META: {'first': 1, 'last': 2, 'episode': 2}})
        self.assertEqual(de.start(meta, 0), '47.00')
        self.assertTrue(meta[de.META]['estimated'])

    def test_a_resume_point_is_the_episodes_own(self):
        meta = meta_for(2, **{de.META: {'first': 1, 'last': 2, 'episode': 2}})
        self.assertEqual(de.start(meta, '40.0'), '70.00')          # 40% of episode 2 = 70% of the file
        meta = meta_for(1, **{de.META: {'first': 1, 'last': 2, 'episode': 1}})
        self.assertEqual(de.start(meta, '40.0'), '20.00')          # 40% of episode 1 = 20% of the file

    def test_the_first_part_starts_where_pov_says(self):
        meta = meta_for(1, **{de.META: {'first': 1, 'last': 2, 'episode': 1}})
        self.assertEqual(de.start(meta, 0), 0)
        self.assertNotIn('estimated', meta[de.META])

    def test_three_episodes(self):
        meta = meta_for(3, **{de.META: {'first': 1, 'last': 3, 'episode': 3}})
        self.assertEqual(de.start(meta, 0), '63.67')
        meta = meta_for(2, **{de.META: {'first': 1, 'last': 3, 'episode': 2}})
        self.assertEqual(de.start(meta, 0), '30.33')

    def test_not_a_double_or_nothing_to_read(self):
        self.assertEqual(de.start(meta_for(2), '35.5'), '35.5')
        meta = meta_for(2, **{de.META: {'first': 1, 'last': 2, 'episode': 2}})
        self.assertEqual(de.start(meta, 'cancel'), 'cancel')
        self.assertEqual(de.start(None, 0), 0)


class Boundary(unittest.TestCase):
    def test_the_chapter_at_the_split_or_just_before(self):
        for marks, expected in (([0.0, 23.6, 47.2, 73.6], 0.472), ([0.0, 44.5, 49.0, 55.0], 0.49),   # the nearest
                                ([0.0, 50.9], 0.509)):                                              # up to 1% after
            got, snapped = de.boundary(0.5, marks)
            self.assertAlmostEqual(got, expected)
            self.assertTrue(snapped)

    def test_never_later_than_one_percent(self):
        self.assertEqual(de.boundary(0.5, [0.0, 51.5, 60.0]), (0.5, False))
        self.assertEqual(de.boundary(0.5, [0.0, 43.0]), (0.5, False))                    # nor 7% before
        self.assertEqual(de.boundary(0.5, []), (0.5, False))


class FakePlayer:
    """POV's player as check_playback_events leaves it: the file's times, then the hook."""

    def __init__(self, meta, total, pos=0.0):
        self.meta, self._total, self._pos, self.seeks = meta, float(total), float(pos), []
        self.intro, self.credits = (40, 95), 2600
        self.set_resume, self.set_watched, self.media_marked = 5, 80, False
        self.mediatype, self.tmdb_id, self.title, self.season, self.episode = 'episode', 32573, 'Strike Back', 1, 2

    def getTime(self):
        return self._pos

    def getTotalTime(self):
        return self._total

    def seekTime(self, value):
        self.seeks.append(round(value, 1))
        self._pos = float(value)

    def tick(self, pos=None):
        if pos is not None:
            self._pos = float(pos)
        self.total_time, self.curr_time = self.getTotalTime(), self.getTime()
        self.current_point = round(float(self.curr_time / self.total_time * 100), 1)
        self.remaining_time = round(self.total_time - self.curr_time)
        de.window(self)


def stamped(episode, first=1, last=2, start=0):
    meta = meta_for(episode, **{de.META: {'first': first, 'last': last, 'episode': episode}})
    de.start(meta, start)
    return meta


class Window(unittest.TestCase):
    def test_a_later_part_is_counted_from_its_chapter(self):
        # the chapter at 47.2% is after where the part began (47%): the start is not moved forward (the reviewer),
        # the part is counted from the chapter
        player = FakePlayer(stamped(2), 5400, pos=0.47 * 5400)
        with mock.patch.object(de, 'chapters', return_value=[0.0, 23.6, 47.2, 73.6]):
            player.tick()
        self.assertEqual(player.seeks, [])
        self.assertEqual([round(x, 3) for x in player.meta[de.META]['window']], [2548.8, 5400.0])
        self.assertEqual((player.curr_time, player.current_point), (0.0, 0.0))
        self.assertEqual(player.remaining_time, round(5400 - 0.47 * 5400))       # the next episode's timing: the file's
        player.tick(0.472 * 5400 + 0.8 * (5400 - 0.472 * 5400))
        self.assertEqual(player.current_point, 80.0)                             # POV's watched mark: 80% of episode 2
        self.assertAlmostEqual(player.total_time, 5400 - 0.472 * 5400)

    def test_a_chapter_before_the_start_moves_it_back(self):
        player = FakePlayer(stamped(2), 5400, pos=0.47 * 5400 + 3)
        with mock.patch.object(de, 'chapters', return_value=[0.0, 45.5, 70.0]):
            player.tick()
        self.assertEqual(player.seeks, [round(0.455 * 5400, 1)])
        self.assertEqual([round(x, 3) for x in player.meta[de.META]['window']], [2457.0, 5400.0])

    def test_a_scene_chapter_after_the_split_never_skips_the_opening(self):
        # the reviewer's case: episode 2 the longer (the part begins before 50%), a scene's chapter at 50.8%
        player = FakePlayer(stamped(2), 5400, pos=0.47 * 5400)
        with mock.patch.object(de, 'chapters', return_value=[46.0, 50.8]):
            player.tick()
        self.assertEqual(player.seeks, [])
        self.assertEqual([round(x, 3) for x in player.meta[de.META]['window']], [2743.2, 5400.0])

    def test_without_chapters_the_even_split(self):
        player = FakePlayer(stamped(2), 5400, pos=0.47 * 5400)
        with mock.patch.object(de, 'chapters', return_value=[]):
            player.tick()
            player.tick(2700 + 1350)
        self.assertEqual(player.seeks, [])
        self.assertEqual(player.meta[de.META]['window'], (2700.0, 5400.0))
        self.assertEqual(player.current_point, 50.0)
        player.tick(2000)                                                        # the viewer went back into episode 1
        self.assertEqual((player.curr_time, player.current_point), (0.0, 0.0))

    def test_the_first_part_ends_at_its_chapter(self):
        player = FakePlayer(stamped(1), 5400, pos=0)
        with mock.patch.object(de, 'chapters', return_value=[0.0, 12.0, 47.2, 80.0]):
            player.tick(1000)
        self.assertEqual(player.seeks, [])                                       # nothing to move at the start
        self.assertEqual([round(x, 3) for x in player.meta[de.META]['window']], [0.0, 2548.8])
        self.assertAlmostEqual(player.current_point, round(1000 / (0.472 * 5400) * 100, 1))
        player.tick(4000)                                                        # into episode 2: episode 1 is done
        self.assertEqual(player.current_point, 100.0)

    def test_a_resumed_part_goes_to_its_place_by_the_chapter(self):
        # 40% of episode 2 was put at 70% of the file (an even split); the chapter says the part starts at 47.2%
        player = FakePlayer(stamped(2, start='40'), 5400, pos=0.7 * 5400)
        with mock.patch.object(de, 'chapters', return_value=[47.2]):
            player.tick()
            self.assertEqual(player.seeks, [round(2548.8 + 0.4 * 2851.2, 1)])
            player.tick(player.getTime())
        self.assertEqual(player.current_point, 40.0)

    def test_a_resumed_part_without_chapters_stays(self):
        player = FakePlayer(stamped(2, start='40'), 5400, pos=0.7 * 5400)
        with mock.patch.object(de, 'chapters', return_value=[]):
            player.tick()
        self.assertEqual(player.seeks, [])
        self.assertEqual(player.current_point, 40.0)

    def test_tmdbs_runtime_of_the_time_slot(self):
        # TMDb says 60 minutes for 42-minute episodes: a file of two (84 minutes) is still two
        meta = stamped(2)
        meta['duration'] = 3600
        player = FakePlayer(meta, 5040, pos=0.47 * 5040)
        with mock.patch.object(de, 'chapters', return_value=[]):
            player.tick()
        self.assertEqual(player.meta[de.META]['window'], (2520.0, 5040.0))

    def test_too_short_for_two_episodes_plays_as_it_is(self):
        player = FakePlayer(stamped(2), 2800, pos=0.47 * 2800)                  # 47 min, its episodes 45 min each
        with mock.patch.object(de, 'chapters', return_value=[]):
            player.tick()
        self.assertEqual(player.seeks, [0.0])
        self.assertFalse(player.meta[de.META]['window'])
        player.tick(1400)
        self.assertEqual((player.curr_time, player.total_time, player.current_point), (1400.0, 2800.0, 50.0))
        resumed = FakePlayer(stamped(2, start='40'), 2800, pos=0.7 * 2800)
        with mock.patch.object(de, 'chapters', return_value=[]):
            resumed.tick()
        self.assertEqual(resumed.seeks, [round(0.4 * 2800, 1)])                  # its own 40%

    def test_the_episodes_own_runtimes(self):
        # the show's runtime is its largest episode's -- a 90-minute special makes two 44-minute episodes "too short"
        meta = stamped(2)
        meta['duration'] = 5400
        player = FakePlayer(meta, 5280, pos=0.47 * 5280)
        with mock.patch.object(de, 'chapters', return_value=[]):
            player.tick()
        self.assertFalse(player.meta[de.META]['window'])
        meta = stamped(2)
        meta['duration'], meta[de.META]['runtime'] = 5400, 2640 + 2700
        player = FakePlayer(meta, 5280, pos=0.47 * 5280)
        with mock.patch.object(de, 'chapters', return_value=[]):
            player.tick()
        self.assertEqual(player.meta[de.META]['window'], (2640.0, 5280.0))

    def test_runtimes_from_povs_season_metadata(self):
        episodes = [{'episode': 1, 'duration': 2640}, {'episode': 2, 'duration': 2700}, {'episode': 3, 'duration': 0}]
        metadata = types.SimpleNamespace(season_episodes_meta=lambda season, meta, info: episodes)
        settings = types.SimpleNamespace(metadata_user_info=lambda: {})
        stubs = {'indexers': types.ModuleType('indexers'), 'indexers.metadata': metadata,
                 'modules': types.ModuleType('modules'), 'modules.settings': settings}
        with mock.patch.dict(sys.modules, stubs):
            self.assertEqual(de.runtime(meta_for(2), 1, 2, (1, 2)), 5340.0)
            self.assertEqual(de.runtime(meta_for(3), 1, 3, (2, 3)), 0)          # an episode without a runtime
            other = meta_for(15, season=6)                                      # pov_episode_order's numbers
            self.assertEqual(de.runtime(other, 6, 16, (15, 16)), 0)
        self.assertEqual(de.runtime(meta_for(2), 1, 2, (1, 2)), 0)              # no POV around: the show's runtime

    def test_no_runtime_no_length_check(self):
        meta = stamped(2)
        meta['duration'] = 0
        player = FakePlayer(meta, 2800, pos=0.47 * 2800)
        with mock.patch.object(de, 'chapters', return_value=[]):
            player.tick()
        self.assertEqual(player.meta[de.META]['window'], (1400.0, 2800.0))

    def test_a_single_file_is_untouched(self):
        player = FakePlayer(meta_for(2), 2700, pos=900)
        player.tick()
        self.assertEqual((player.curr_time, player.total_time, player.current_point), (900.0, 2700.0, 33.3))

    def test_no_length_yet(self):
        player = FakePlayer(stamped(2), 0, pos=0)            # the hook must not divide by a zero length
        player.total_time, player.curr_time, player.current_point = 0, 0, 0
        de.window(player)
        self.assertNotIn('window', player.meta[de.META])

    def test_the_part_is_published_and_cleared(self):
        props = {}
        window = types.SimpleNamespace(setProperty=props.__setitem__, clearProperty=lambda k: props.pop(k, None))
        xbmcgui = types.SimpleNamespace(Window=lambda _id: window)
        import json
        with mock.patch.dict(sys.modules, {'xbmcgui': xbmcgui}), mock.patch.object(de, 'chapters', return_value=[]):
            meta = meta_for(2, tmdb_id=32573, **{de.META: {'first': 1, 'last': 2, 'episode': 2, 'season': 1}})
            de.start(meta, 0)
            # Wizard 0.5.78: before the file's length is known, its episodes (for the subtitles' search)
            self.assertEqual(json.loads(props[de.PROPERTY]),
                             {'tmdb': '32573', 'season': 1, 'first': 1, 'last': 2, 'episode': 2, 'pending': 1})
            FakePlayer(meta, 5400, pos=2538).tick()
            self.assertEqual(json.loads(props[de.PROPERTY]),
                             {'tmdb': '32573', 'season': 1, 'first': 1, 'last': 2, 'episode': 2,
                              'start': 2700.0, 'end': 5400.0, 'total': 5400.0,
                              'parts': [[0.0, 2700.0], [2700.0, 5400.0]], 'cut': 'split'})
            de.unpublish()
        self.assertNotIn(de.PROPERTY, props)

    def test_every_part_is_published(self):
        # Wizard 0.5.78: the subtitles join the file's episodes, each where its part begins -- by the same chapters
        props = {}
        window = types.SimpleNamespace(setProperty=props.__setitem__, clearProperty=lambda k: props.pop(k, None))
        xbmcgui = types.SimpleNamespace(Window=lambda _id: window)
        import json
        marks = [0.0, 10.0, 32.0, 50.0, 66.5, 90.0]                 # 32% and 66.5%: the parts' chapters
        with mock.patch.dict(sys.modules, {'xbmcgui': xbmcgui}), mock.patch.object(de, 'chapters', return_value=marks):
            meta = stamped(1, last=3)
            meta['tmdb_id'], meta[de.META]['season'] = 32573, 1
            player = FakePlayer(meta, 8000, pos=10)
            player.tick()
            got = json.loads(props[de.PROPERTY])
        self.assertEqual(got['parts'], [[0.0, 2560.0], [2560.0, 5320.0], [5320.0, 8000.0]])
        self.assertEqual((got['start'], got['end'], got['cut']), (0.0, 2560.0, 'chapter'))
        self.assertEqual(player.meta[de.META]['window'], (0.0, 2560.0))      # the part counted as before

    def test_every_play_clears_an_earlier_part(self):
        # a play that failed never reached its end (the reviewer): the next play of any source clears its part
        props = {de.PROPERTY: '{"tmdb": "32573"}'}
        window = types.SimpleNamespace(setProperty=props.__setitem__, clearProperty=lambda k: props.pop(k, None))
        xbmcgui = types.SimpleNamespace(Window=lambda _id: window)
        with mock.patch.dict(sys.modules, {'xbmcgui': xbmcgui}):
            de.stamp(meta_for(2), {'name': 'Strike.Back.S01E02.720p.HDTV.x264-BiA'})
        self.assertNotIn(de.PROPERTY, props)

    def test_a_file_of_one_episode_clears_what_was_published(self):
        props = {}
        window = types.SimpleNamespace(setProperty=props.__setitem__, clearProperty=lambda k: props.pop(k, None))
        xbmcgui = types.SimpleNamespace(Window=lambda _id: window)
        with mock.patch.dict(sys.modules, {'xbmcgui': xbmcgui}), mock.patch.object(de, 'chapters', return_value=[]):
            meta = stamped(2)
            self.assertIn(de.PROPERTY, props)                                  # pending
            FakePlayer(meta, 2800, pos=0.47 * 2800).tick()                     # 47 min: one episode after all
        self.assertNotIn(de.PROPERTY, props)

    def test_the_periodic_resume_point_is_the_episodes(self):
        periodic = load('pov_periodic_bookmark')
        saved = []
        ws = types.SimpleNamespace(set_bookmark=lambda *a, **k: saved.append(a))
        settings = types.SimpleNamespace(watched_indicators=lambda: 0)
        player = FakePlayer(stamped(2), 5400, pos=2538)
        with mock.patch.object(de, 'chapters', return_value=[]):
            player.tick()
            player._povil_saved_at, player._povil_saved_time = -10 ** 9, None
            player.tick(2700 + 900)
            periodic.tick(player, ws, settings)
        self.assertEqual(saved, [('episode', 32573, 900.0, 2700.0, 'Strike Back', 1, 2)])


def following(episode, first=1, last=2, start=0, total=5400, pos=0.0, episode_type=int):
    """A play of `episode` from a file of first..last that may follow the file (stamp() said so)."""
    meta = stamped(episode, first, last, start)
    meta[de.META].update({'follow': True, 'season': 1})
    meta.update({'tmdb_id': 32573, 'episode': episode_type(episode)})
    player = FakePlayer(meta, total, pos=pos)
    player.episode, player.watched = episode_type(episode), []
    return player


def loop(player, pos):
    """One second of POV's playback loop: the times, the hook, then POV's own 80% watched mark."""
    player.tick(pos)
    if not player.media_marked and player.current_point >= player.set_watched:
        player.media_marked = True
        player.watched.append(int(player.episode))


class Follow(unittest.TestCase):
    """Wizard 0.5.80 (step 4): the episode follows the file into its later parts."""

    def setUp(self):
        self.no_chapters = mock.patch.object(de, 'chapters', return_value=[])
        self.no_chapters.start()
        self.kept = mock.patch.object(de, '_keep_place')
        self.keep = self.kept.start()

    def tearDown(self):
        mock.patch.stopall()

    def test_episode_1_plays_on_into_episode_2(self):
        player = following(1)
        loop(player, 100)
        self.assertEqual((player.episode, player.meta[de.META]['window']), (1, (0.0, 2700.0)))
        loop(player, 2200)                                           # 81% of episode 1: POV marks it
        self.assertEqual(player.watched, [1])
        loop(player, 2750)                                           # into episode 2
        self.assertEqual((player.episode, player.meta['episode'], player.media_marked), (2, 2, False))
        self.assertEqual(player.meta[de.META]['window'], (2700.0, 5400.0))
        self.assertEqual((player.curr_time, player.total_time, player.current_point), (50.0, 2700.0, 1.9))
        loop(player, 2700 + 0.79 * 2700)
        self.assertEqual(player.watched, [1])
        loop(player, 2700 + 0.8 * 2700)                              # 80% of episode 2: POV marks episode 2
        self.assertEqual(player.watched, [1, 2])
        self.assertEqual(player.remaining_time, round(5400 - 4860))   # the next episode's timing: the file's
        self.keep.assert_not_called()
        # POV's next episode reads meta['episode']: episode 3, the one after the file
        self.assertEqual(player.meta['episode'] + 1, 3)

    def test_the_stop_keeps_the_place_of_the_episode_that_plays(self):
        player = following(1)
        for pos in (100, 2200, 2750, 2700 + 810):
            loop(player, pos)
        # what POV's stop reads: its media_watched_marker keeps episode 2's resume point at 30%
        self.assertEqual((player.episode, player.media_marked, player.curr_time, player.total_time,
                          player.current_point), (2, False, 810.0, 2700.0, 30.0))

    def test_a_part_left_mid_way_keeps_its_place(self):
        player = following(1)
        loop(player, 100)
        loop(player, 810)                                            # 30% of episode 1
        loop(player, 3000)                                           # the viewer went on to episode 2
        self.assertEqual(player.episode, 2)
        self.keep.assert_called_once_with(player, 1, (810.0, 2700.0, 30.0))
        self.assertEqual(player.watched, [])

    def test_the_place_is_the_periodic_resume_points(self):
        self.kept.stop()
        periodic = load('pov_periodic_bookmark')
        calls = []
        ws = types.SimpleNamespace(set_bookmark=lambda *a, **k: calls.append(('local', a, k)),
                                   trakt_progress=lambda *a, **k: calls.append(('trakt', a, k)),
                                   mdbl_progress=lambda *a, **k: calls.append(('mdblist', a, k)))
        for indicators in (0, 1, 2):
            settings = types.SimpleNamespace(watched_indicators=lambda value=indicators: value)
            with mock.patch.dict(sys.modules, {'pov_periodic_bookmark': periodic}), \
                    mock.patch.object(de, '_pov', return_value=(ws, settings)):
                player = following(1)
                loop(player, 100)
                loop(player, 810)
                loop(player, 3000)
        self.assertEqual(calls, [
            ('local', ('episode', 32573, 810.0, 2700.0, 'Strike Back', 1, 1), {'refresh': 'false'}),
            ('trakt', ('set_progress', 'episode', 32573, 29.8, 1, 1), {'refresh': False}),
            ('mdblist', ('set_progress', 'episode', 32573, 29.8, 1, 1), {'refresh': False})])

    def test_under_five_percent_nothing_is_kept(self):
        player = following(1)
        loop(player, 50)
        loop(player, 3000)
        self.assertEqual(player.episode, 2)
        self.keep.assert_not_called()

    def test_back_into_the_episode_asked_for(self):
        player = following(1)
        loop(player, 2200)                                           # episode 1 watched
        loop(player, 2700 + 800)                                     # episode 2 at 29.6%
        loop(player, 1000)                                           # back into episode 1
        self.assertEqual((player.episode, player.meta['episode'], player.media_marked), (1, 1, True))
        self.keep.assert_called_once_with(player, 2, (800.0, 2700.0, 29.6))
        loop(player, 2300)
        self.assertEqual(player.watched, [1])                        # marked once
        loop(player, 2800)                                           # and on into episode 2 again
        self.assertEqual((player.episode, player.media_marked), (2, False))

    def test_a_later_episode_never_goes_back(self):
        # episode 2 starts 3% before its part, in episode 1's: it stays episode 2, as before
        player = following(2, start=0, pos=0.47 * 5400)
        loop(player, 0.47 * 5400)
        loop(player, 1000)
        self.assertEqual((player.episode, player.meta['episode'], player.curr_time), (2, 2, 0.0))
        self.keep.assert_not_called()

    def test_three_episodes(self):
        player = following(1, last=3, total=8100)
        for pos in (100, 2200, 2800, 2700 + 2200, 5500, 5400 + 2300):
            loop(player, pos)
        self.assertEqual((player.watched, player.episode, player.meta['episode']), ([1, 2, 3], 3, 3))
        middle = following(2, last=3, total=8100, pos=0.3 * 8100)
        for pos in (0.3 * 8100, 2700 + 2200, 5500, 5400 + 2300):
            loop(middle, pos)
        self.assertEqual((middle.watched, middle.episode), ([2, 3], 3))

    def test_the_parts_by_their_chapters(self):
        self.no_chapters.stop()
        with mock.patch.object(de, 'chapters', return_value=[0.0, 47.2]):
            player = following(1)
            loop(player, 100)
            loop(player, 2540)                                       # before the chapter at 47.2% (2548.8 s)
            self.assertEqual(player.episode, 1)
            loop(player, 2560)
        self.assertEqual(player.episode, 2)
        self.assertAlmostEqual(player.curr_time, 2560 - 2548.8)

    def test_pov_keeps_its_own_type_for_the_episode(self):
        player = following(1, episode_type=str)
        loop(player, 100)
        loop(player, 2800)
        self.assertEqual((player.episode, player.meta['episode']), ('2', '2'))

    def test_never_where_a_part_is_not_one_tmdb_episode(self):
        player = following(1)
        player.meta[de.META]['follow'] = False
        loop(player, 2200)
        loop(player, 3000)
        self.assertEqual((player.episode, player.current_point, player.watched), (1, 100.0, [1]))
        # what stamp() says
        for searched, custom, entries, expected in (
                ({'season': 1, 'episode': 1}, {}, {}, True),
                ({'season': 1, 'episode': 2}, {}, {}, False),                          # release numbers searched
                ({'season': 1, 'episode': 1}, {'custom_episode': 2}, {}, False),
                ({'season': 1, 'episode': 1}, {'custom_season': 1, 'custom_episode': 1}, {}, True),
                ({'season': 1, 'episode': 1}, {}, {(1, 2): [(1, 2), (1, 3)]}, False)):  # E02 in the order table
            meta = dict(meta_for(1, tmdb_id=32573, search_info=searched), **custom)
            with table(entries):
                de.stamp(meta, {'name': 'Show.S01E01E02.mkv'}, None)
            got = meta.get(de.META, {}).get('follow')
            self.assertEqual(got, expected, (searched, custom, entries))

    def test_a_file_of_one_episode_after_all(self):
        player = following(1, total=2600)                            # 43 min: one episode (SHORT)
        loop(player, 100)
        loop(player, 2000)
        self.assertEqual((player.episode, player.curr_time), (1, 2000.0))
        self.keep.assert_not_called()


class Segments(unittest.TestCase):
    def test_introdb_times_of_the_single_episode(self):
        later = FakePlayer(stamped(2), 5400)
        de.segments(later)
        self.assertEqual((later.intro, later.credits), (None, None))
        first = FakePlayer(stamped(1), 5400)
        de.segments(first)
        self.assertEqual((first.intro, first.credits), ((40, 95), None))
        single = FakePlayer(meta_for(2), 2700)
        de.segments(single)
        self.assertEqual((single.intro, single.credits), ((40, 95), 2600))


# POV 6.12.04 / 6.12.06 modules/player.py, the lines the hooks stand by (both versions alike)
PLAYER = '''class POVPlayer:
\tdef run(self, url, filename, meta, progress_media=None):
\t\ttry:
\t\t\tself.meta = meta
\t\t\tbookmark = self.check_bookmarks()
\t\t\tif bookmark == 'cancel': return progress_media() if callable(progress_media) else None
\t\t\tself.meta.update({'url': url, 'bookmark': bookmark})
\t\t\tlistitem = self.make_listitem()
\t\t\tlistitem.setProperty('StartPercent', str(bookmark))
\t\t\tself.play(listitem)
\t\t\tkodi_utils.clear_local_bookmarks()
\t\texcept: pass

\tdef check_playback_events(self):
\t\ttry:
\t\t\tself.total_time, self.curr_time = self.getTotalTime(), self.getTime()
\t\t\tself.current_point = round(float(self.curr_time/self.total_time * 100), 1)
\t\t\tself.remaining_time = round(self.total_time - self.curr_time)
\t\t\tif not self.subs_searched:
\t\t\t\tself.exec_task('subtitles')
\t\texcept: pass

\tdef episode_handler(self):
\t\tself.intro, self.credits = SegmentScraper(self.imdb_id, self.season, self.episode).run()
\t\tif self.intro is not None and self.skip_intro_enabled:
\t\t\tself.exec_task('skip_intro')
'''
PLAY_FILE = '''def play_file(self, item, link, POVPlayer, progress_media):
\tif True:
\t\treturn POVPlayer().run(link, item.get('name'), self.meta, progress_media)
'''


class PlayerHooks(unittest.TestCase):
    IDS = ('pov_double_episode_start', 'pov_double_episode_window', 'pov_double_episode_segments',
           'pov_double_episode_unpublish', 'pov_periodic_bookmark')

    def patched(self):
        e, cfg = engine(), config()
        text = PLAYER
        for pid in self.IDS:
            text, _changed, status = e._apply_single_patch(text, dict(cfg[pid]), '\n')
            self.assertEqual(status, 'applied', pid)
        compile(text, 'player', 'exec')
        return text

    def test_the_hooks_stand_where_they_must(self):
        text = self.patched()
        self.assertLess(text.index('pov_double_episode.begin(self, bookmark, listitem)'),
                        text.index("listitem.setProperty('StartPercent', str(bookmark))"))
        # the part's times before the Wizard's periodic resume point reads them, after the remaining time
        self.assertLess(text.index('self.remaining_time = round('), text.index('pov_double_episode.window(self)'))
        self.assertLess(text.index('pov_double_episode.window(self)'), text.index('self._povil_periodic(self, ws, settings)'))
        self.assertLess(text.index('.run()\n'), text.index('pov_double_episode.segments(self)'))
        self.assertLess(text.index('pov_double_episode.segments(self)'), text.index('if self.intro is not None'))
        self.assertLess(text.index('kodi_utils.clear_local_bookmarks()'), text.index('pov_double_episode.unpublish()'))
        for pid in self.IDS[:4]:
            self.assertTrue(config()[pid]['optional'], pid)

    def test_the_player_starts_a_later_part_in_the_middle(self):
        text = self.patched()
        listitem = types.SimpleNamespace(props={})
        listitem.setProperty = listitem.props.__setitem__
        scope = {'kodi_utils': types.SimpleNamespace(clear_local_bookmarks=lambda: None)}
        stubs = {'pov_double_episode': de, 'xbmcvfs': types.SimpleNamespace(translatePath=lambda value: '')}
        with mock.patch.dict(sys.modules, stubs), mock.patch.object(sys, 'path', list(sys.path)):
            exec(text, scope)
            cls = scope['POVPlayer']
            for meta, bookmark, expected in ((stamped(2), 0, '47.00'), (stamped(2), '40', '70.00'),
                                             (meta_for(2), '35', '35'), (stamped(1), 0, '0')):
                meta[de.META].pop('estimated', None) if de.META in meta else None
                player = cls()
                player.check_bookmarks = lambda b=bookmark: b
                player.make_listitem = lambda: listitem
                player.play = lambda item: None
                player.run('https://x.example/f.mkv', 'f', meta)
                self.assertEqual(listitem.props['StartPercent'], expected, (meta.get(de.META), bookmark))

    def test_the_stamp_before_povs_player(self):
        e, cfg = engine(), config()
        text, _changed, status = e._apply_single_patch(PLAY_FILE, dict(cfg['pov_double_episode_stamp']), '\n')
        self.assertEqual(status, 'applied')
        self.assertLess(text.index('pov_double_episode.stamp(self.meta, item, link)'), text.index('return POVPlayer()'))
        older = PLAY_FILE.replace("item.get('name'), ", '')
        text, _changed, status = e._apply_single_patch(older, dict(cfg['pov_double_episode_stamp']), '\n')
        self.assertEqual(status, 'applied')
        scope = {}
        with mock.patch.dict(sys.modules, {'pov_double_episode': de, 'pov_episode_order': NO_TABLE,
                                           'xbmcvfs': types.SimpleNamespace(translatePath=lambda value: '')}), \
                mock.patch.object(sys, 'path', list(sys.path)):
            exec(text, scope)
            owner = types.SimpleNamespace(meta=meta_for(2))
            got = scope['play_file'](owner, {'name': 'x', 'povil_span': [1, 2]}, 'https://x.example/f.mkv',
                                     lambda: types.SimpleNamespace(run=lambda *a: 'played'), None)
        self.assertEqual(got, 'played')
        self.assertEqual(owner.meta[de.META], {'first': 1, 'last': 2, 'episode': 2, 'season': 1, 'runtime': 0,
                                               'follow': True})


if __name__ == '__main__':
    unittest.main()
