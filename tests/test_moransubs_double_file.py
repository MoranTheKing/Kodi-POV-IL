"""Subtitles for an episode played from a file of two episodes (MoranSubs 0.3.120, Wizard 0.5.78).

Strike Back season 1 (Dec 2026): its Blu-ray files are S01E01-E02, S01E03-E04, S01E05-E06. Wizdom lists the Hebrew
subtitles made for those files under the first episode only (E01 / E03 / E05), so playing episode 2 of such a file
found only the broadcast's single-episode subtitles, timed from the start of episode 2 alone.
"""
import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / 'service.subtitles.kodipovilai'
WIZARD = ROOT / 'plugin.program.kodipovilwizard/resources/libs/patches/pov_double_episode.py'


def _load():
    stubs = dict((n, mock.MagicMock(name=n)) for n in
                 ('xbmc', 'xbmcaddon', 'xbmcgui', 'xbmcvfs', 'xbmcplugin'))
    with mock.patch.dict(sys.modules, stubs):
        sys.path.insert(0, str(ADDON))
        try:
            from resources.lib import double_part, kodi_utils, subsync, translate  # noqa: F401
        finally:
            sys.path.remove(str(ADDON))
        mods = dict((k, v) for k, v in sys.modules.items()
                    if k in stubs or k == 'resources' or k.startswith('resources.'))
    return double_part, kodi_utils, subsync, translate, mods


dp, ku, subsync, translate, MODS = _load()


class Case(unittest.TestCase):
    def setUp(self):
        mods = mock.patch.dict(sys.modules, MODS)
        mods.start()
        self.addCleanup(mods.stop)

    def fake(self, name, obj):
        """resources.lib.<name> replaced: `from . import name` reads the package's attribute first."""
        for patch in (mock.patch.dict(sys.modules, {'resources.lib.' + name: obj}),
                      mock.patch.object(MODS['resources.lib'], name, obj, create=True)):
            patch.start()
            self.addCleanup(patch.stop)


def _wizard():
    spec = importlib.util.spec_from_file_location('pov_double_episode_for_subs', WIZARD)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


WIZ = _wizard()

# The real names (Wizdom, Strike Back season 1, 9 Dec 2026)
E1_ROWS = ['Strike.Back.S01E01-E02.720p.BluRay.x264-AVCHD', 'Strike.Back.S01E01-E02.BDRip.XviD-AVCDVD',
           'Strike.Back.S01E01.720p.HDTV.x264-BiA', 'Strike.Back.S01E01.HDTV.XviD-BiA',
           'Strike.S01E01.1080p.AMZN.WEB-DL.DDP5.1.1.H.264-SAMUEL98']
E2_ROWS = ['Strike.Back.S01E02.720p.HDTV.x264-BiA', 'Strike.Back.S01E02.HDTV.XviD-BiA',
           'Strike.S01E02.1080p.AMZN.WEB-DL.DDP5.1.1.H.264-SAMUEL98']
PLAYING = 'Strike.Back.S01E01E02.1080p.BluRay.x264-SHORTBREHD.mkv'

MARK = {'tmdb': '32573', 'season': 1, 'first': 1, 'last': 2, 'episode': 2, 'start': 2700.0, 'end': 5400.0,
        'total': 5400.0, 'parts': [[0.0, 2700.0], [2700.0, 5400.0]], 'cut': 'split'}


def info(episode=2, **extra):
    value = {'tmdb_id': '32573', 'imdb_id': 'tt1492179', 'season': '1', 'episode': str(episode),
             'tmdb_season': '1', 'tmdb_episode': str(episode), 'picked_release': PLAYING, 'is_episode': True,
             'tvshow': 'Strike Back'}
    value.update(extra)
    return value


def srt(*cues):
    return '\n\n'.join('%d\n%s --> %s\n%s' % (i, a, b, t) for i, (a, b, t) in enumerate(cues, 1)) + '\n'


class Names(Case):
    NAMES = ['Show.S01E01E02.1080p', 'Show.S01E01-E02.720p', 'Show.S01E01-02', 'Show.1x01-02', 'Show.S01E01.E02',
             'Show.S01E01-S01E02', 'Show.S01E01 & E02', 'Show.S01E01+E02', 'Show.S01E01-E03', 'Show.S01E01-E05',
             'Show - S01E05 - 7 Days Later', 'Show.S01E01.2.Broke.Girls', 'Show.S02E01E02', 'Show.S01E02',
             'Strike.Back.S01E01-E02.720p.BluRay.x264-AVCHD', 'Friends.6x15-16.DVDRip', 'Show.S01E09E10']

    def test_the_same_reading_as_the_wizards(self):
        for name in self.NAMES:
            for season in (1, 2, 6):
                self.assertEqual(dp.span(name, season), WIZ.span(name, season), (name, season))

    def test_episodes(self):
        self.assertEqual(dp.episodes('Strike.Back.S01E02.720p.HDTV.x264-BiA', 1), (2, 2))
        self.assertEqual(dp.episodes('Strike.Back.S01E01-E02.BDRip.XviD-AVCDVD', 1), (1, 2))
        self.assertEqual(dp.episodes('Show.S01E01-E05', 1), (1, 5))
        self.assertIsNone(dp.episodes('Show.S02E01', 1))
        self.assertIsNone(dp.episodes('Show.2014.1080p', 1))

    def test_family(self):
        self.assertEqual(dp.family('Strike.Back.S01E02.720p.HDTV.x264-BiA', 1),
                         dp.family('Strike.Back.S01E01.720p.HDTV.x264-BiA.srt', 1))
        self.assertNotEqual(dp.family('Strike.Back.S01E02.720p.HDTV.x264-BiA', 1),
                            dp.family('Strike.Back.S01E01.HDTV.XviD-BiA', 1))
        self.assertEqual(dp.family('Show.S01E09.WEB', 1), dp.family('Show.S01E10.WEB', 1))
        self.assertEqual(dp.family('Strike.Back.S01E01-E02.BDRip', 1), '')

    def test_fits(self):
        d = {'first': 1, 'last': 2, 'season': 1, 'episode': 2}
        self.assertEqual([n for n in E1_ROWS + E2_ROWS if dp.fits(n, d)], E1_ROWS[:2])
        self.assertTrue(dp.fits(PLAYING, d))
        self.assertFalse(dp.fits('Strike.Back.S01E03-E04.BDRip', d))
        self.assertFalse(dp.fits(E1_ROWS[0], None))


class Published(Case):
    def test_the_wizards_mark_for_what_plays(self):
        got = dp.published(info(), read=lambda: dict(MARK))
        self.assertEqual((got['first'], got['last'], got['episode'], got['parts'], got['total']),
                         (1, 2, 2, [(0.0, 2700.0), (2700.0, 5400.0)], 5400.0))

    def test_another_title_season_or_episode(self):
        for change in ({'tmdb': '1399'}, {'season': 2}, {'episode': 1}, {'first': 3, 'last': 4}):
            self.assertIsNone(dp.published(info(), read=lambda: dict(MARK, **change)), change)
        self.assertIsNone(dp.published(info(tmdb_id=''), read=lambda: dict(MARK)))
        self.assertIsNone(dp.published(info(), read=lambda: None))
        self.assertIsNone(dp.published(info(), read=lambda: 'text'))

    def test_the_release_orders_numbers_or_tmdbs(self):
        # pov_episode_order: the Wizard's numbers are the searched ones (the release order's)
        mark = dict(MARK, season=6, episode=16, first=15, last=16)
        self.assertTrue(dp.published(info(season='6', episode='16', tmdb_season='6', tmdb_episode='15'),
                                     read=lambda: mark))

    def test_parts_that_do_not_add_up_are_left_out(self):
        for parts in ([[0.0, 2700.0]], [[0.0, 2700.0], [2650.0, 5400.0]], [[10.0, 2700.0], [2700.0, 5400.0]],
                      [[0.0, 30.0], [30.0, 5400.0]], [[0.0, 2700.0], [2700.0, 5000.0]], 'x'):
            got = dp.published(info(), read=lambda: dict(MARK, parts=parts))
            self.assertTrue(got)
            self.assertNotIn('parts', got, parts)

    def test_a_pending_mark_is_waited_for(self):
        marks = [{'tmdb': '32573', 'season': 1, 'first': 1, 'last': 2, 'episode': 2, 'pending': 1}] * 3 + [MARK]
        clock = iter(range(100))
        got = dp.published(info(), wait=10, read=lambda: marks.pop(0), sleep=lambda s: None,
                           clock=lambda: next(clock))
        self.assertIn('parts', got)
        still = {'tmdb': '32573', 'season': 1, 'first': 1, 'last': 2, 'episode': 2, 'pending': 1}
        clock = iter(range(100))
        got = dp.published(info(), wait=3, read=lambda: still, sleep=lambda s: None, clock=lambda: next(clock))
        self.assertTrue(got['pending'])
        self.assertNotIn('parts', got)
        self.assertTrue(dp.published(info(), read=lambda: still)['pending'])      # no wait: as it is

    def test_a_mark_of_another_file(self):
        # a play that failed left its mark; another file of the same episode plays now (the reviewer)
        self.assertIsNone(dp.published(info(), read=lambda: dict(MARK), total=2700.0))
        self.assertTrue(dp.published(info(), read=lambda: dict(MARK), total=5403.0))
        self.assertTrue(dp.published(info(), read=lambda: dict(MARK), total=0))          # not known yet
        pending = {'tmdb': '32573', 'season': 1, 'first': 1, 'last': 2, 'episode': 2, 'pending': 1}
        self.assertTrue(dp.published(info(), read=lambda: pending, total=2700.0))        # nothing to compare yet
        player = types.SimpleNamespace(getTotalTime=lambda: 2700.0)
        with mock.patch.dict(sys.modules, {'xbmc': types.SimpleNamespace(Player=lambda: player)}):
            self.assertIsNone(dp.playing(info(picked_release=''), read=lambda: dict(MARK)))
        with mock.patch.dict(sys.modules, {'xbmc': mock.MagicMock()}):             # a stub's answer is no length
            self.assertTrue(dp.published(info(), read=lambda: dict(MARK)))

    def test_playing_by_the_name_without_the_wizard(self):
        got = dp.playing(info(), read=lambda: None)
        self.assertEqual((got['first'], got['last'], got['source']), (1, 2, 'name'))
        self.assertNotIn('parts', got)
        self.assertIsNone(dp.playing(info(picked_release='Strike.Back.S01E02.720p.HDTV.x264-BiA'), read=lambda: None))
        self.assertIsNone(dp.playing(info(episode=3), read=lambda: None))       # the file does not hold episode 3


class Times(Case):
    TEXT = srt(('00:00:01,000', '00:00:03,500', 'one'), ('00:44:10,000', '00:44:12,000', 'two\nlines'))

    def test_place(self):
        got = dp.place(self.TEXT, 2700)
        self.assertEqual(dp.cues(got), [(2701000, 2703500, 'one'), (5350000, 5352000, 'two\nlines')])
        self.assertIn('00:45:01,000 --> 00:45:03,500', got)
        self.assertIsNone(dp.place('not a subtitle', 10))

    def test_crlf_bom_and_short_fractions(self):
        text = '﻿1\r\n00:00:01,5 --> 00:00:02.25\r\nשלום\r\nעולם\r\n\r\n\r\n2\r\n00:00:03,000 --> 00:00:04,000\r\nx\r\n'
        self.assertEqual(dp.cues(text), [(1500, 2250, 'שלום\r\nעולם'), (3000, 4000, 'x')])
        self.assertNotIn('\r', dp.place(text, 0))
        self.assertIn('שלום\nעולם', dp.place(text, 0))

    def test_join(self):
        e1 = srt(('00:00:05,000', '00:00:06,000', 'e1 first'), ('00:44:50,000', '00:44:59,000', 'e1 last'),
                 ('00:45:30,000', '00:45:31,000', 'e1 next time on'))
        e2 = srt(('00:00:02,000', '00:00:04,000', 'e2 first'))
        got = dp.cues(dp.join([(e2, 2700.0, 5400.0), (e1, 0.0, 2700.0)]))
        self.assertEqual(got, [(5000, 6000, 'e1 first'), (2690000, 2699000, 'e1 last'),
                               (2702000, 2704000, 'e2 first')])            # in order; e1's trailer left out
        cut = dp.cues(dp.join([(srt(('00:44:58,000', '00:45:03,000', 'held')), 0.0, 2700.0)]))
        self.assertEqual(cut, [(2698000, 2700000, 'held')])                 # ends at its part's end
        self.assertIsNone(dp.join([('nothing', 0.0, 10.0)]))
        numbers = [line for line in dp.join([(e2, 2700.0, 5400.0), (e1, 0.0, 2700.0)]).split('\n')
                   if line.isdigit()]
        self.assertEqual(numbers, ['1', '2', '3'])


class EpisodeGuards(Case):
    def test_the_playing_files_name_holds_the_episode(self):
        self.assertFalse(ku.release_conflicts_with_episode('Strike.Back.S01E01-E02.1080p.BluRay', 1, 2))
        self.assertFalse(ku.release_conflicts_with_episode('Strike.Back.S01E01-02.1080p.BluRay', 1, 2))
        self.assertFalse(ku.release_conflicts_with_episode('Strike.Back.S01E01E02.1080p.BluRay', 1, 1))
        self.assertTrue(ku.release_conflicts_with_episode('Strike.Back.S01E03-E04.1080p.BluRay', 1, 2))
        self.assertTrue(ku.release_conflicts_with_episode('Strike.Back.S01E03.1080p', 1, 2))
        self.assertFalse(ku.release_conflicts_with_episode('Strike.Back.S01E02.1080p', 1, 2))

    def test_subtitle_rows(self):
        with mock.patch.object(dp, '_read', return_value=dict(MARK)):
            self.assertFalse(subsync._names_other_episode(E1_ROWS[0], info()))   # made for the file that plays
            self.assertFalse(subsync._names_other_episode(E2_ROWS[0], info()))
            self.assertTrue(subsync._names_other_episode(E1_ROWS[2], info()))    # episode 1's
        single = info(picked_release='Strike.Back.S01E02.720p.HDTV.x264-BiA')
        with mock.patch.object(dp, '_read', return_value=None):
            # episode 2 from a single file: the double's subtitle is timed to another file's episode 2
            self.assertTrue(subsync._names_other_episode(E1_ROWS[0], single))
            self.assertTrue(subsync._names_other_episode('Strike.Back.S01E01E02.BluRay', single))
            # episode 1 from a single file: as before (its first part starts where episode 1 does)
            self.assertFalse(subsync._names_other_episode(E1_ROWS[0], info(1, picked_release='S.S01E01.WEB')))


def row(name, source='wizdom', kind='human_he'):
    link = json.dumps({'type': 'engine', 'source': source, 'filename': name, 'language': 'Hebrew',
                       'download_data': {'id': name}})
    return {'filename': '%s — %s' % (source, name), 'language': 'he', 'link': link, '_engine_kind': kind}


class Search(Case):
    def setUp(self):
        super().setUp()
        self.decode = mock.patch.object(translate, '_decode_link', side_effect=lambda link: json.loads(link))
        self.decode.start()
        self.addCleanup(self.decode.stop)

    def bridge(self, by_episode, busy=False):
        calls = []

        def search(i, modal_progress=True, cache_only=False):
            calls.append((i['season'], i['episode'], modal_progress, cache_only))
            return [row(n) for n in by_episode.get(int(i['episode']), [])]
        fake = types.SimpleNamespace(search=search, providers_busy=lambda: busy,
                                     wait_for_providers=mock.MagicMock(return_value=True))
        return fake, calls

    def test_the_first_episodes_rows_made_for_the_file(self):
        fake, calls = self.bridge({1: E1_ROWS})
        self.fake('subs_engine_bridge', fake)
        with mock.patch.object(dp, '_read', return_value=dict(MARK)):
            got = translate._double_file_rows(info(), [row(n) for n in E2_ROWS])
        self.assertEqual([translate._row_release(r) for r in got], E1_ROWS[:2] + E2_ROWS)
        self.assertEqual([bool(r.get('_double_sibling')) for r in got], [True, True, False, False, False])
        self.assertEqual(calls, [('1', '1', False, False)])

    def test_episode_one_of_the_file_searches_episode_two(self):
        fake, calls = self.bridge({2: E2_ROWS + ['Strike.Back.S01E01E02.BluRay.x264-OTHER']})
        found = [row(n) for n in E1_ROWS[2:] + E1_ROWS[:2]]
        self.fake('subs_engine_bridge', fake)
        with mock.patch.object(dp, '_read', return_value=dict(MARK, episode=1, start=0.0, end=2700.0)):
            got = translate._double_file_rows(info(1), found)
        self.assertEqual([translate._row_release(r) for r in got][:3],
                         E1_ROWS[:2] + ['Strike.Back.S01E01E02.BluRay.x264-OTHER'])
        self.assertEqual(len(got), 6)

    def test_one_row_of_a_providers_release(self):
        # Ktuvit lists the subtitle made for the file under both of its episodes (QA, 9 Dec 2026: two rows)
        def ktuvit(name, uid):
            r = row(name, source='ktuvit')
            payload = json.loads(r['link'])
            payload['download_data'] = {'id': uid}
            r['link'] = json.dumps(payload)
            return r
        fake = types.SimpleNamespace(
            search=lambda i, modal_progress=True, cache_only=False: [ktuvit(E1_ROWS[1], 'listed-under-e1'),
                                                                     row(E1_ROWS[1])],
            providers_busy=lambda: False)
        self.fake('subs_engine_bridge', fake)
        with mock.patch.object(dp, '_read', return_value=dict(MARK)):
            got = translate._double_file_rows(info(), [ktuvit(E1_ROWS[1], 'listed-under-e2')])
        self.assertEqual([(json.loads(r['link'])['source'], json.loads(r['link'])['download_data']['id']) for r in got],
                         [('ktuvit', 'listed-under-e2'), ('wizdom', E1_ROWS[1])])

    def test_a_lingering_provider_is_waited_for(self):
        fake, calls = self.bridge({1: E1_ROWS}, busy=True)
        self.fake('subs_engine_bridge', fake)
        with mock.patch.object(dp, '_read', return_value=dict(MARK)):
            translate._double_file_rows(info(), [])
            translate._double_file_rows(info(), [], quick=True)
        fake.wait_for_providers.assert_called_once_with(12)
        self.assertEqual(calls, [('1', '1', False, False), ('1', '1', False, True)])

    def test_a_single_file_is_untouched(self):
        fake, calls = self.bridge({1: E1_ROWS})
        found = [row(n) for n in E2_ROWS]
        self.fake('subs_engine_bridge', fake)
        with mock.patch.object(dp, '_read', return_value=None):
            got = translate._double_file_rows(info(picked_release='Strike.Back.S01E02.720p.HDTV.x264-BiA'), found)
        self.assertIs(got, found)
        self.assertEqual(calls, [])

    def test_the_pool_of_the_first_episode(self):
        fake_pool = types.SimpleNamespace(lookup=lambda i: {
            '1': [{'hash': 'a', 'release': E1_ROWS[0], 'kind': 'ai'}, {'hash': 'b', 'release': E1_ROWS[2]}],
            '2': []}[i['episode']])
        with mock.patch.object(translate, 'pool', fake_pool), mock.patch.object(dp, '_read', return_value=MARK):
            got = translate._double_file_pool(info(), [{'hash': 'c', 'release': E2_ROWS[0]}])
        self.assertEqual([v['hash'] for v in got], ['c', 'a'])

    def test_autosub_puts_the_files_own_subtitle_first(self):
        rows = [row(n) for n in E2_ROWS[:1] + E1_ROWS[:1]]
        with mock.patch.object(subsync, '_decode_link', side_effect=lambda link: json.loads(link)), \
                mock.patch.object(subsync, '_is_human_hebrew_candidate', return_value=True), \
                mock.patch.object(ku, 'get_setting', return_value='true'), \
                mock.patch.object(dp, '_read', return_value=dict(MARK)):
            got = subsync.rank_ready_candidates(info(), rows)
        self.assertEqual(translate._row_release(got[0]), E1_ROWS[0])


class Delivery(Case):
    E2 = srt(('00:00:02,000', '00:00:04,000', 'episode two'))
    E1 = srt(('00:00:05,000', '00:00:06,000', 'episode one'))

    def setUp(self):
        super().setUp()
        self.dir = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__('shutil').rmtree(self.dir, ignore_errors=True))
        self.path = os.path.join(self.dir, 'e2.he.srt')
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write(self.E2)
        e1 = os.path.join(self.dir, 'e1.he.srt')
        with open(e1, 'w', encoding='utf-8') as f:
            f.write(self.E1)
        rows = {1: [row('Strike.Back.S01E01.HDTV.XviD-BiA'), row('Strike.Back.S01E01.720p.HDTV.x264-BiA'),
                    row('Strike.Back.S01E01.720p.HDTV.x264-BiA', kind='mt_he')]}
        self.downloads = []

        def download(payload, for_delivery=True):
            self.downloads.append(payload['filename'])
            return e1
        self.bridge = types.SimpleNamespace(
            search=lambda i, modal_progress=True, cache_only=False: [
                dict(r) for r in rows.get(int(i['episode']), [])] if cache_only else self.fail('searched'),
            download=download)
        player = mock.MagicMock()
        player.getTotalTime.return_value = 5400.4
        self.xbmc = types.SimpleNamespace(Player=lambda: player)
        self.fake('subs_engine_bridge', self.bridge)
        for patch in (mock.patch.dict(sys.modules, {'xbmc': self.xbmc}),
                      mock.patch.object(translate, '_decode_link', side_effect=lambda link: json.loads(link)),
                      mock.patch.object(ku, 'cache_dir', return_value=self.dir)):
            patch.start()
            self.addCleanup(patch.stop)

    def deliver(self, release, mark=MARK):
        with mock.patch.object(dp, '_read', return_value=dict(mark) if mark else None):
            return translate._double_file_delivery(info(), self.path, release)

    def read(self, path):
        with open(path, encoding='utf-8') as f:
            return dp.cues(f.read())

    def test_put_at_its_part_and_joined_with_the_same_release(self):
        out, made = self.deliver('Strike.Back.S01E02.720p.HDTV.x264-BiA')
        self.assertTrue(made)
        self.assertNotEqual(out, self.path)
        self.assertEqual(self.read(out), [(5000, 6000, 'episode one'), (2702000, 2704000, 'episode two')])
        self.assertEqual(self.downloads, ['Strike.Back.S01E01.720p.HDTV.x264-BiA'])   # human, same release
        self.assertEqual(self.read(self.path), [(2000, 4000, 'episode two')])        # the source unchanged

    def test_alone_when_no_other_episode_of_its_release(self):
        out, made = self.deliver('Strike.S01E02.1080p.AMZN.WEB-DL.DDP5.1.1.H.264-SAMUEL98')
        self.assertTrue(made)
        self.assertEqual(self.read(out), [(2702000, 2704000, 'episode two')])
        self.assertEqual(self.downloads, [])

    def test_left_as_it_is(self):
        for release, mark in ((E1_ROWS[0], MARK),                                   # made for the file
                              ('', MARK), ('Strike.Back.HDTV', MARK),               # the name says nothing
                              ('Strike.Back.S01E03.HDTV', MARK),                    # not of the file
                              ('Strike.Back.S01E02.HDTV.XviD-BiA', None),           # no mark
                              ('Strike.Back.S01E02.HDTV.XviD-BiA', dict(MARK, total=4000.0, parts=[
                                  [0.0, 2000.0], [2000.0, 4000.0]]))):              # the parts of another file
            self.assertEqual(self.deliver(release, mark), (self.path, False), release)

    def test_no_parts_known_after_the_wait(self):
        pending = {'tmdb': '32573', 'season': 1, 'first': 1, 'last': 2, 'episode': 2, 'pending': 1}
        with mock.patch.object(translate, '_double_file', return_value=dp._valid(pending, info())):
            self.assertEqual(translate._double_file_delivery(info(), self.path, E2_ROWS[0]), (self.path, False))

    def test_the_siblings_search_is_by_its_own_numbers(self):
        sib = translate._double_sibling_info(info(), {'season': 1}, 1)
        self.assertEqual((sib['season'], sib['episode']), ('1', '1'))
        self.assertNotIn('tmdb_episode', sib)
        self.assertNotIn('tmdb_season', sib)

    def test_progressive_deliveries_at_the_part(self):
        # the reviewer: an AI job's preview and chunks reach the player before its final file
        got = []
        cb = translate._double_file_progressive(info(), lambda phase, payload: got.append((phase, payload)))
        with mock.patch.object(dp, '_read', return_value=dict(MARK)):
            cb('first_ready', {'fallback_text': self.E2, 'release': 'Strike.Back.S01E02.HDTV.XviD-BiA'})
            cb('chunk_ready', {'merged_text': self.E2, 'release': 'Strike.Back.S01E02.HDTV.XviD-BiA', 'completed': 1})
            cb('chunk_ready', {'merged_text': self.E2, 'release': E1_ROWS[0]})            # made for the file
            cb('chunk_ready', {'merged_text': self.E2, 'release': ''})                   # nothing said
            cb('done', {'success': True, 'path': 'x', 'release': 'Strike.Back.S01E02.HDTV.XviD-BiA'})
        with mock.patch.object(dp, '_read', return_value=None):
            cb('chunk_ready', {'merged_text': self.E2, 'release': 'Strike.Back.S01E02.HDTV.XviD-BiA'})
        texts = [dp.cues(p.get('fallback_text') or p.get('merged_text') or '') for _, p in got]
        self.assertEqual(texts[0], [(2702000, 2704000, 'episode two')])
        self.assertEqual(texts[1], [(2702000, 2704000, 'episode two')])
        self.assertEqual(got[1][1]['completed'], 1)
        self.assertEqual(texts[2:4], [[(2000, 4000, 'episode two')]] * 2)
        self.assertEqual(got[4], ('done', {'success': True, 'path': 'x', 'release': 'Strike.Back.S01E02.HDTV.XviD-BiA'}))
        self.assertEqual(texts[5], [(2000, 4000, 'episode two')])

    def test_the_delivery_skips_subsync_for_a_made_file(self):
        fake_subsync = types.SimpleNamespace(process=mock.MagicMock(return_value=('synced', {})))
        self.fake('subsync', fake_subsync)
        with mock.patch.object(ku, 'stage_subtitle_delivery') as stage, \
                mock.patch.object(dp, '_read', return_value=dict(MARK)):
            sel = {'token': 't', 'link_hash': 'l', 'stream_hash': 's'}
            out = translate._sync_hebrew_delivery(info(), self.path, E2_ROWS[0], selection=sel)
            self.assertTrue(os.path.basename(out).startswith('double_'))
            stage.assert_called_once_with(out, selection=sel, status='unverified', source='double')
            fake_subsync.process.assert_not_called()
            out = translate._sync_hebrew_delivery(info(), self.path, E1_ROWS[0], selection=sel)
            self.assertEqual(out, 'synced')                                       # made for the file: SubSync


if __name__ == '__main__':
    unittest.main()
