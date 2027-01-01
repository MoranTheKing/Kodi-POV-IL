"""Wizard 0.5.72 / MoranSubs 0.3.119: a series' episodes by the release order where TMDb merged two-part episodes.

A viewer, Dec 2026 (via the owner): Friends has fewer episodes on TMDb than on IMDb (228 / 236). The second parts
could not be chosen, and every episode after a merged one was searched one file early (TMDb's S06E16 "Unagi" is the
files' S06E17). patches/pov_episode_order.py, its table episode_order.json (tools/episode_order_build.py).
"""
import datetime
import importlib.util
import json
import os
import runpy
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
WIZ = ROOT / 'plugin.program.kodipovilwizard'
PATCHES = WIZ / 'resources/libs/patches'
SUBS = ROOT / 'service.subtitles.kodipovilai/resources/lib'


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


order = load(PATCHES / 'pov_episode_order.py', 'povil_episode_order_under_test')
build = load(ROOT / 'tools/episode_order_build.py', 'povil_episode_order_build_under_test')

# Friends (TMDb 1668), season 6 as TMDb and TVmaze have it (air dates; TVmaze splits two two-parters)
TMDB_S06 = [(1, '1999-09-23'), (2, '1999-09-30'), (3, '1999-10-07'), (4, '1999-10-14'), (5, '1999-10-21'),
            (6, '1999-11-04'), (7, '1999-11-11'), (8, '1999-11-18'), (9, '1999-11-25'), (10, '1999-12-09'),
            (11, '2000-01-06'), (12, '2000-01-13'), (13, '2000-02-03'), (14, '2000-02-10'), (15, '2000-02-17'),
            (16, '2000-02-24'), (17, '2000-03-09'), (18, '2000-03-23'), (19, '2000-04-06'), (20, '2000-04-27'),
            (21, '2000-05-04'), (22, '2000-05-11'), (23, '2000-05-18')]
TVM_S06 = TMDB_S06[:15] + [(16, '2000-02-17')] + [(e + 1, d) for e, d in TMDB_S06[15:22]] + [(24, '2000-05-18'), (25, '2000-05-18')]
TABLE = {'1668': {'6': {'15': [15, 16], '16': [17], '17': [18], '18': [19], '19': [20], '20': [21], '21': [22],
                        '22': [23], '23': [24, 25]}}}


class Align(unittest.TestCase):
    TODAY = datetime.date(2026, 12, 7)

    def test_friends_season_6(self):
        m = build.align(TMDB_S06, TVM_S06, self.TODAY)
        self.assertEqual(m[14], [14])
        self.assertEqual(m[15], [15, 16])
        self.assertEqual(m[16], [17])
        self.assertEqual(m[23], [24, 25])
        self.assertEqual(build.changed(m), TABLE['1668']['6'])

    def test_a_couple_of_days_apart_still_aligns(self):
        tvm = list(TVM_S06)
        tvm[10] = (11, '2000-01-04')                              # (Friends S05E16: 25 / 23 Feb on the two sites)
        self.assertEqual(build.changed(build.align(TMDB_S06, tvm, self.TODAY)), TABLE['1668']['6'])

    def test_what_does_not_align_is_left_out(self):
        self.assertIsNone(build.align(TMDB_S06, TMDB_S06, self.TODAY))       # the same count: nothing to do
        bad = TVM_S06[:5] + [(6, '1999-12-25')] + TVM_S06[6:]
        self.assertIsNone(build.align(TMDB_S06, bad, self.TODAY))
        self.assertIsNone(build.align(TMDB_S06, TVM_S06 + TVM_S06 + TVM_S06, self.TODAY))
        # a season of another shape (anime: TMDb's one long season, TVmaze's two) is never forced
        self.assertIsNone(build.align(TMDB_S06[:5], TVM_S06, self.TODAY))

    def test_only_two_part_episodes_are_merges(self):
        self.assertTrue(build.parts_named('The One That Could Have Been (1)', 'The One That Could Have Been (2)'))
        self.assertTrue(build.parts_named('Stress Relief, Part 1', 'Stress Relief, Part 2'))
        self.assertTrue(build.parts_named('Genesis', 'Genesis'))
        # another cut of a series (El Chapo's "Capítulo 1" + "Capítulo 2" in TMDb's "Episode 1") is not
        self.assertFalse(build.parts_named('Capítulo 1', 'Capítulo 2', 'Episode 1'))
        self.assertFalse(build.parts_named('Escape y Amenaza', 'Última Huida', 'Episode 61'))
        self.assertFalse(build.parts_named('', ''))

    def test_a_part_beside_another_episode_is_not_a_merge(self):
        # a recap before the finale's second hour, a special's "Part 1" after the season's last episode, a show's
        # next stage (The Voice S09, Red vs. Blue S09, The X Factor S01 as TVmaze has them, 8 Dec 2026)
        self.assertFalse(build.parts_named('Recap: Live Final Performances', 'Live Finale, Part 2', 'Live Finale, Part 2'))
        self.assertFalse(build.parts_named('Hate to Say Goodbye', 'Red vs. Blue: The Project Freelancer Saga, Part 1'))
        self.assertFalse(build.parts_named('The Bootcamp: Part 2', "Judges' Houses", 'Episode 7: The Boot Camp Part 2'))
        # parts named on both still are (The Jeffersons S07: "(Part 2)" + "(Part 3)"; Duck Dynasty S09)
        self.assertTrue(build.parts_named('The Jeffersons Go to Hawaii (Part 2)', 'The Jeffersons Go to Hawaii (Part 3)'))
        self.assertTrue(build.parts_named('100th Episode: RV There Yet? (1)', 'RV There Yet? (2)'))
        self.assertTrue(build.parts_named('Finale Part Un', 'Finale Part Deux', 'Final Parts Un & Deux'))

    def test_a_merge_takes_the_episodes_aired_with_it(self):
        # Dr. Quinn S01: the two-hour pilot (1 Jan 1993) is TVmaze's "Pilot (1)" + "Pilot (2)" (1 Jan), not
        # "Pilot (2)" with the next day's "Epidemic" -- the same count of merges, fewer days apart
        tmdb = [(1, '1993-01-01'), (2, '1993-01-02'), (3, '1993-01-09')]
        tvm = [(1, '1993-01-01'), (2, '1993-01-01'), (3, '1993-01-02'), (4, '1993-01-09')]
        self.assertEqual(build.align(tmdb, tvm, self.TODAY), {1: [1, 2], 2: [3], 3: [4]})

    def test_the_files_order_decides(self):
        # TVDB's official order (the files'): The Good Place S02 has 12 episodes, "Everything Is Great!" one of them;
        # TVmaze has 13 (its first two halves). 0.5.72 mapped it and searched the season one episode too far.
        page = ''.join('<tr>\n<td>S02E%02d</td>\n<td>\n<a href="/series/x/episodes/%d">\n%s\n</a>\n</td></tr>' % (e, e, n)
                       for e, n in enumerate(['Everything Is Great!', 'Dance Dance Resolution', 'Team Cockroach'], 1))
        tvdb = build.tvdb_names(page, 2)
        self.assertEqual(tvdb, {1: 'Everything Is Great!', 2: 'Dance Dance Resolution', 3: 'Team Cockroach'})
        tvm = {1: 'Everything Is Great! (1)', 2: 'Everything Is Great! (2)', 3: 'Dance Dance Resolution',
               4: 'Team Cockroach'}
        self.assertFalse(build.files_split(tvdb, tvm, {1: [1, 2], 2: [3], 3: [4]}))
        # Friends S06 on TVDB: "The One That Could Have Been" (1) and (2) are E15 and E16 -- kept
        tvdb = {e: 'Ep %d' % e for e in range(1, 26)}
        tvdb.update({15: 'The One That Could Have Been (1)', 16: 'The One That Could Have Been (2)',
                     24: 'The One with the Proposal (1)', 25: 'The One with the Proposal (2)'})
        tvm = dict(tvdb)
        tvm.update({15: 'The One That Could Have Been, Part 1', 16: 'The One That Could Have Been, Part 2'})
        self.assertTrue(build.files_split(tvdb, tvm, TABLE['1668']['6']))
        # the same count but another episode split (The Office S07 style): names decide
        tvdb2 = dict(tvdb)
        tvdb2.update({15: 'Goodbye, Michael', 16: 'The Inner Circle'})
        self.assertFalse(build.files_split(tvdb2, tvm, TABLE['1668']['6']))
        self.assertFalse(build.files_split(None, tvm, TABLE['1668']['6']))       # no TVDB page: left out
        # one episode, worded two ways on the two sites
        self.assertTrue(build._same_name("The One with Chandler and Monica's Wedding (1)",
                                         "The One with Monica and Chandler's Wedding, Part 1"))
        self.assertTrue(build._same_name('A Regular Epic Final Battle (3)',
                                         'A Regular Show Epic Final Battle: The Power (Part 3)'))
        self.assertFalse(build._same_name('Lecture Circuit (1)', 'Stress Relief (1)'))
        self.assertFalse(build._same_name(None, 'Exodus (3)'))
        self.assertIsNone(build.tvdb_names('<html>no rows</html>', 2))

    def test_reviewed_series_are_left_out(self):
        for tmdb_id in (1998, 2527, 4318, 46195, 57389, 84910):
            self.assertIn(tmdb_id, build.LEFT_OUT)
        table = json.loads((PATCHES / 'episode_order.json').read_text(encoding='utf-8'))
        self.assertFalse(set(table['shows']) & {str(k) for k in build.LEFT_OUT})

    def test_where_the_files_are_cut_otherwise_than_tvdb(self):
        """A viewer, 1 Jan 2027: "Lost, season 1: episode 25 is missing" -- TVDB has 24, and nearly every release 25."""
        shows = json.loads((PATCHES / 'episode_order.json').read_text(encoding='utf-8'))['shows']
        self.assertEqual(shows['4607']['1'], {'24': [24, 25]})
        self.assertEqual(shows['1516']['1']['2'], [3], 'the files call "Children of Jamestown" S01E03')
        self.assertEqual((shows['32754']['1']['1'], shows['32754']['1']['11']), ([1, 2], [12, 13]))
        for show, seasons in build.BY_THE_FILES.items():
            for season in seasons:
                self.assertIn(str(season), shows[str(show)], 'built anew, and it is gone')
        self.assertIn('BY_THE_FILES.get(int(tmdb_id), ())', Path(build.__file__).read_text('utf-8'))
        self.assertNotIn('136311', shows, 'Shrinking: no file has a twelfth episode')

    def test_checking_every_series_resumes_and_retries(self):
        # --all: two TVmaze shows of one TMDb series are checked once; a series with no answer is left undone and
        # checked by the next run with the same --state; the top list adds only what the index did not lead to
        # (5 and 6 are two TVmaze shows of TMDb's 50: the first a wrong pairing -- it does not keep the second out)
        index = [{'id': 1, 'externals': {'thetvdb': 11}}, {'id': 2, 'externals': {'imdb': 'tt2'}},
                 {'id': 3, 'externals': {'thetvdb': 33}}, {'id': 4, 'externals': {}},
                 {'id': 5, 'externals': {'thetvdb': 55}}, {'id': 6, 'externals': {'imdb': 'tt6'}}]
        tmdb = {1: 10, 2: 10, 3: 30, 5: 50, 6: 50}
        calls, flaky = [], {30: 1}

        def order(client, tmdb_id, today=None, tvm=None):
            calls.append(tmdb_id)
            if flaky.get(tmdb_id):
                flaky[tmdb_id] -= 1
                raise RuntimeError('no answer')
            right = tmdb_id in (10, 40) or (tmdb_id == 50 and tvm['id'] == 6)
            return {'1': {'1': [1, 2]}} if right else {}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(build, 'tvmaze_index', lambda client: list(index)), \
                mock.patch.object(build, 'tmdb_for', lambda client, tvm: tmdb.get(tvm['id'])), \
                mock.patch.object(build, 'top_ids', lambda client, count: [10, 40]), \
                mock.patch.object(build, 'EXTRA', ()), mock.patch.object(build, 'show_order', order), \
                mock.patch('builtins.print'):
            state = os.path.join(tmp, 'state.json')
            shows, checked = build.check_all(None, 2, state, workers=1)
            self.assertEqual(sorted(shows), ['10', '40', '50'])
            self.assertEqual(sorted(calls), [10, 30, 40, 50, 50])     # 2 not asked: 10 already found
            saved = json.loads(Path(state).read_text(encoding='utf-8'))
            self.assertNotIn(30, saved['tmdb_done'])
            self.assertEqual(saved['tvmaze_done'], [1, 2, 5, 6])       # 4 has no TVDB / IMDb id: never asked
            del calls[:]
            shows, checked = build.check_all(None, 2, state, workers=1)
            self.assertEqual(calls, [30])
            self.assertEqual((sorted(shows), checked), (['10', '40', '50'], 4))

    def test_the_tvdb_id_falls_back_to_tvmaze(self):
        # TMDb found through IMDb often has no TVDB id; TVmaze's show has one -- the files' check still runs
        class Fake(object):
            asked = []

            def tmdb(self, path, **params):
                if path.endswith('/season/1'):
                    return {'episodes': [{'episode_number': e, 'air_date': d, 'name': n} for e, d, n in
                                         ((1, '1993-01-01', 'Pilot'), (2, '1993-01-02', 'Epidemic'),
                                          (3, '1993-01-09', 'Other'))]}
                return {'first_air_date': '1993-01-01', 'external_ids': {'imdb_id': 'tt1'},
                        'seasons': [{'season_number': 1, 'episode_count': 3}]}

            def tvmaze(self, path):
                return [{'season': 1, 'number': e, 'airdate': d, 'name': n, 'type': 'regular'} for e, d, n in
                        ((1, '1993-01-01', 'Pilot (1)'), (2, '1993-01-01', 'Pilot (2)'),
                         (3, '1993-01-02', 'Epidemic'), (4, '1993-01-09', 'Other'))]

            def tvdb_season(self, tvdb_id, season):
                self.asked.append(tvdb_id)
                return {1: 'Pilot (1)', 2: 'Pilot (2)', 3: 'Epidemic', 4: 'Other'} if tvdb_id == 77 else None
        tvm = {'id': 9, 'premiered': '1993-01-01', 'externals': {'thetvdb': 77}}
        client = Fake()
        self.assertEqual(build.show_order(client, 5, self.TODAY, tvm=tvm), {'1': {'1': [1, 2], '2': [3], '3': [4]}})
        self.assertEqual(client.asked, [77])

    class Site(object):
        """TMDb, TVmaze and TVDB with one season each: [(episode, air date, name)]; TVDB as TVmaze has it."""
        def __init__(self, tmdb, tvm):
            self.tmdb_eps, self.tvm_eps = tmdb, tvm

        def tmdb(self, path, **params):
            if path.endswith('/season/1'):
                return {'episodes': [{'episode_number': e, 'air_date': d, 'name': n} for e, d, n in self.tmdb_eps]}
            return {'first_air_date': '1995-10-02', 'external_ids': {'imdb_id': 'tt1', 'tvdb_id': 7},
                    'seasons': [{'season_number': 1, 'episode_count': len(self.tmdb_eps)}]}

        def tvmaze(self, path):
            return [{'season': 1, 'number': e, 'airdate': d, 'name': n, 'type': 'regular'} for e, d, n in self.tvm_eps]

        def tvdb_season(self, tvdb_id, season):
            return {e: n for e, d, n in self.tvm_eps}

    TVM = {'id': 9, 'premiered': '1995-10-02'}

    def test_names_put_two_episodes_tmdb_lists_the_other_way_round_back(self):
        # Deep Space Nine S04 (8 Dec 2026): TMDb's "Little Green Men" is 6 Nov, TVmaze's and TVDB's 13 Nov
        tmdb = [(1, '1995-10-02', 'The Way of the Warrior'), (2, '1995-10-09', 'The Visitor'),
                (3, '1995-11-06', 'Little Green Men'), (4, '1995-11-13', 'Starship Down'), (5, '1995-11-20', 'Kahless')]
        tvm = [(1, '1995-10-02', 'The Way of the Warrior (1)'), (2, '1995-10-02', 'The Way of the Warrior (2)'),
               (3, '1995-10-09', 'The Visitor'), (4, '1995-11-06', 'Starship Down'),
               (5, '1995-11-13', 'Little Green Men'), (6, '1995-11-20', 'Kahless')]
        order = build.show_order(self.Site(tmdb, tvm), 580, self.TODAY, tvm=self.TVM)
        self.assertEqual(order, {'1': {'1': [1, 2], '2': [3], '3': [5], '5': [6]}})     # (4 is TMDb's own 4)
        # a name that matches none of the others' places: the dates' order stays
        tmdb[2] = (3, '1995-11-06', 'Something Else')
        order = build.show_order(self.Site(tmdb, tvm), 580, self.TODAY, tvm=self.TVM)
        self.assertEqual(order, {'1': {'1': [1, 2], '2': [3], '3': [4], '4': [5], '5': [6]}})

    def test_a_season_where_tvmaze_repeats_a_number_is_left_out(self):
        # Half & Half S02 on TVmaze: two episodes numbered 10 (0.5.75's first run made "[10, 10]" of them)
        tmdb = [(9, '2003-11-17', 'Nine'), (10, '2003-11-24', 'Shower'), (11, '2003-12-01', 'Eleven')]
        tvm = [(9, '2003-11-17', 'Nine'), (10, '2003-11-24', 'Shower'), (10, '2003-11-24', 'Shower'),
               (11, '2003-12-01', 'Eleven')]
        self.assertEqual(build.show_order(self.Site(tmdb, tvm), 619, self.TODAY, tvm=self.TVM), {})

    def test_unaired_episodes_are_left_out(self):
        future = TMDB_S06 + [(24, '2030-01-01')]
        self.assertEqual(build.changed(build.align(future, TVM_S06, self.TODAY)), TABLE['1668']['6'])


class Lookup(unittest.TestCase):
    def setUp(self):
        self.patch = mock.patch.object(order, '_table', TABLE)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_release_numbers(self):
        self.assertEqual(order.release(1668, 6, 16), [(6, 17)])
        self.assertEqual(order.release('1668', '6', '15'), [(6, 15), (6, 16)])
        self.assertIsNone(order.release(1668, 6, 14))
        self.assertIsNone(order.release(1668, 5, 16))
        self.assertIsNone(order.release(1399, 1, 1))
        self.assertIsNone(order.release(None, 1, 1))

    def test_the_shipped_table_reads(self):
        data = order.table(str(PATCHES / 'episode_order.json'))
        self.assertIn('1668', data)
        self.assertEqual(data['1668']['6']['16'], [17])
        self.assertEqual(data['1668']['6']['15'], [15, 16])

    def test_a_season_lists_a_merged_episode_as_its_parts(self):
        items = [{'season': 6, 'episode': e, 'title': 'E%d' % e, 'duration': 2700 if e in (15, 23) else 1320}
                 for e in (14, 15, 16, 23)]
        out = order.expand(1668, items)
        self.assertEqual([(i['episode'], i.get('povil_rel'), i.get('povil_part')) for i in out],
                         [(14, None, None), (15, 15, 1), (15, 16, 2), (16, 17, None), (23, 24, 1), (23, 25, 2)])
        self.assertEqual(out[2]['title'], 'E15 (חלק 2)')
        self.assertEqual([i['duration'] for i in out], [1320, 1350, 1350, 1320, 1350, 1350])
        self.assertEqual(items[1]['title'], 'E15')                         # POV's own items untouched
        self.assertIs(order.expand(1399, items), items)
        url = 'plugin://plugin.video.pov/?mode=play_media&tmdb_id=1668&season=6&episode=15'
        self.assertEqual(order.part_url(url, out[2]), url + '&povil_part=2')
        self.assertEqual(order.part_url(url, out[0]), url)

    def test_an_item_keeps_tmdb_s_number(self):
        # (skins play by ListItem.Episode -- FENtastic's "נגן Pov": a release number there would be shifted twice)
        tag = mock.Mock()
        order.stamp(tag, {'season': 6, 'episode': 16, 'povil_rel': 17}, 1668, 0, state={})
        tag.setEpisode.assert_not_called()
        tag.setPlaycount.assert_not_called()
        tag = mock.Mock()
        order.stamp(tag, {'season': 6, 'episode': 15, 'povil_rel': 15, 'povil_part': 1, 'povil_parts': 2}, 1668, 0,
                    state={'1668:6:15': [1, 0]})
        tag.setPlaycount.assert_called_once_with(1)                       # part 1 watched, the episode not yet

    def test_the_next_episode_row_names_the_part(self):
        self.assertEqual(order.label('6x15 - X', 1668, 6, 15, state={}), '6x15 - X (חלק 1)')
        self.assertEqual(order.label('6x15 - X', 1668, 6, 15, state={'1668:6:15': [1, 0]}), '6x15 - X (חלק 2)')
        self.assertEqual(order.label('6x16 - Y', 1668, 6, 16, state={}), '6x16 - Y')


def source(**kw):
    s = types.SimpleNamespace(tmdb_id='1668', season=6, episode=16, custom_season=None, custom_episode=None, params={})
    s.__dict__.update(kw)
    return s


class Playing(unittest.TestCase):
    def setUp(self):
        self.patch = mock.patch.object(order, '_table', TABLE)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = os.path.join(tmp.name, 'episode_parts.json')
        self.patch2 = mock.patch.object(order, '_state_path', lambda: self.state)
        self.patch2.start()
        self.addCleanup(self.patch2.stop)

    def test_searched_by_the_release_numbers(self):
        s = source()
        order.apply(s)
        self.assertEqual((s.custom_season, s.custom_episode, s.povil_part), (6, 17, None))
        s = source(episode=14)
        order.apply(s)
        self.assertEqual((s.custom_season, s.custom_episode), (None, None))
        s = source(custom_season=6, custom_episode=3)                     # POV's own "Scrape From Episode Group"
        order.apply(s)
        self.assertEqual((s.custom_season, s.custom_episode), (6, 3))
        s = source(season='', episode='')                                 # a film
        order.apply(s)
        self.assertIsNone(s.custom_episode)

    def test_a_merged_episode_plays_part_by_part(self):
        s = source(episode=15)
        order.apply(s)
        self.assertEqual((s.custom_episode, s.povil_part), (15, (1, 2)))
        meta = {'tmdb_id': '1668', 'season': 6, 'episode': 15, 'ep_name': 'Could Have Been', 'title': 'Friends'}
        order.stamp_meta(s, meta)
        # the search reads ep_name: the part's suffix only in the player
        self.assertEqual((meta['povil_part'], meta['ep_name']), ('1/2', 'Could Have Been'))
        order.publish(meta)
        order.publish(meta)
        self.assertEqual(meta['ep_name'], 'Could Have Been (חלק 1)')       # never twice
        self.assertFalse(order.no_resume(meta))                           # part 1 is the one under way
        # watched to its end: noted, the resume point cleared, the episode NOT marked
        player = types.SimpleNamespace(meta=meta, tmdb_id='1668', season=6, episode=15)
        ws = mock.Mock()
        self.assertTrue(order.part_watched(player, ws))
        ws.erase_bookmark.assert_called_once_with('episode', '1668', 6, 15)
        self.assertTrue(order.no_resume(meta))                            # part 1 again: from its beginning
        # the autoplay's next episode: part 2 of the same episode
        nmeta, params = order.next_part(dict(meta))
        self.assertEqual((params['season'], params['episode'], params['povil_part']), (6, 15, 2))
        self.assertEqual(nmeta['ep_name'], 'Could Have Been (חלק 2)')
        # the next press without a part ("הפרק הבא"): part 2
        s = source(episode=15)
        order.apply(s)
        self.assertEqual((s.custom_episode, s.povil_part), (16, (2, 2)))
        # an explicit part wins
        s = source(episode=15, params={'povil_part': '1'})
        order.apply(s)
        self.assertEqual((s.custom_episode, s.povil_part), (15, (1, 2)))
        # the last part watched: POV marks the episode, the note goes
        meta2 = dict(meta, povil_part='2/2')
        self.assertFalse(order.part_watched(types.SimpleNamespace(meta=meta2, tmdb_id='1668', season=6, episode=15), ws))
        self.assertEqual(order.read_state(self.state), {})
        self.assertIsNone(order.next_part(meta2))
        self.assertIsNone(order.next_part({'season': 6, 'episode': 16}))

    def test_other_episodes_are_left_to_pov(self):
        meta = {'tmdb_id': '1668', 'season': 6, 'episode': 16}
        self.assertFalse(order.no_resume(meta))
        self.assertFalse(order.part_watched(types.SimpleNamespace(meta=meta, tmdb_id='1668', season=6, episode=16), mock.Mock()))
        s = source()
        order.apply(s)
        order.stamp_meta(s, meta)
        self.assertNotIn('povil_part', meta)

    def test_old_and_damaged_notes_are_dropped(self):
        order.write_state({'1:1:1': [1, 0], '2:1:1': [1, 10 ** 10], '3:1:1': [1, 'x'], '4:1:1': 'x'}, self.state,
                          now=10 ** 10)
        self.assertEqual(list(order.read_state(self.state)), ['2:1:1'])
        # a damaged note in the file never stops a part from being noted
        with open(self.state, 'w', encoding='utf-8') as f:
            json.dump({'9:1:1': [1, 'bad']}, f)
        meta = {'tmdb_id': '1668', 'season': 6, 'episode': 15, 'povil_part': '1/2'}
        self.assertTrue(order.part_watched(types.SimpleNamespace(meta=meta, tmdb_id='1668', season=6, episode=15),
                                           mock.Mock()))
        self.assertEqual(order.done_part(1668, 6, 15), 1)


class Subtitles(unittest.TestCase):
    def window(self):
        props = {}
        win = types.SimpleNamespace(setProperty=lambda k, v: props.__setitem__(k, v),
                                    clearProperty=lambda k: props.pop(k, None),
                                    getProperty=lambda k: props.get(k, ''))
        return props, types.SimpleNamespace(Window=lambda wid: win)

    def test_the_release_numbers_are_published_and_read(self):
        props, gui = self.window()
        with mock.patch.dict(sys.modules, {'xbmcgui': gui}):
            order.publish({'mediatype': 'episode', 'tmdb_id': '1668', 'season': 6, 'episode': 16,
                           'custom_season': 6, 'custom_episode': 17})
            self.assertEqual(props[order.RELEASE_PROPERTY], '1668|6|16|6|17')
            src = (SUBS / 'kodi_utils.py').read_text(encoding='utf-8')
            ns = {}
            start = src.index("RELEASE_PROPERTY = 'povil.play.release'")
            exec(compile(src[start:src.index('def current_video_info():')], 'kodi_utils', 'exec'), ns)
            self.assertEqual(ns['RELEASE_PROPERTY'], order.RELEASE_PROPERTY)
            self.assertEqual(ns['release_numbers']('1668', '6', '16'), ('6', '17'))
            self.assertEqual(ns['release_numbers']('1668', '6', '15'), ('6', '15'))
            self.assertEqual(ns['release_numbers']('1399', '6', '16'), ('6', '16'))
            order.publish({'mediatype': 'episode', 'tmdb_id': '1668', 'season': 6, 'episode': 14})
            self.assertNotIn(order.RELEASE_PROPERTY, props)
            order.publish({'mediatype': 'episode', 'tmdb_id': '1668', 'season': 6, 'episode': 16,
                           'custom_season': 6, 'custom_episode': 17})
            order.unpublish()
            self.assertNotIn(order.RELEASE_PROPERTY, props)
        self.assertIn("release_numbers(info['tmdb_id'], info['season'], info['episode'])", src)
        for name in ('subs_engine/general.py', 'subs_filename_publisher.py'):
            self.assertIn('_povil_ku.release_numbers(', (SUBS / name).read_text(encoding='utf-8'), name)
        # TMDb's credits (the AI translation's cast) stay by TMDb's numbers
        self.assertIn("info['tmdb_season'], info['tmdb_episode'] = info['season'], info['episode']", src)
        translate = (SUBS / 'translate.py').read_text(encoding='utf-8')
        body = translate[translate.index('def _title_cast('):]
        self.assertLess(body.index("episode = info.get('tmdb_episode')"), body.index('tmdb_helper.fetch_cast('))


# POV 6.12.04's lines around each hook, as far as the hooks need them
POV = {
    'resources/lib/modules/sources.py': (
        "class ConfigLoader:\n"
        "\tdef apply(self, source, params=None):\n"
        "\t\tparams_get = source.params.get\n"
        "\t\tsource.custom_season = self._as_int(params_get('custom_season'), None)\n"
        "\t\tsource.custom_episode = self._as_int(params_get('custom_episode'), None)\n"
        "\t\tsource.mediatype = 'episode' if source.episode else 'movie'\n"
        "class MetaBuilder:\n"
        "\tdef build(self, source):\n"
        "\t\tmeta = self.get_meta(source)\n"
        "\t\tfor i in ('custom_title', 'custom_year', 'custom_season', 'custom_episode'):\n"
        "\t\t\tif getattr(source, i, False): meta[i] = getattr(source, i, '')\n"
        "\t\texpiry_times = get_cache_expiry(source.mediatype, meta, source.season)\n"
        "\t\tsearch_info = {'total_seasons': meta.get('total_seasons', ''), 'season': source.season}\n"
        "\t\tmeta.update({\n"
        "\t\t\t'search_info': search_info, 'mediatype': source.mediatype,\n"
        "\t\t})\n"
        "\t\treturn meta\n"),
    'resources/lib/modules/player.py': (
        "class POVPlayer:\n"
        "\tdef run(self, url, filename, meta, progress_media=None):\n"
        "\t\ttry:\n"
        "\t\t\tself.season, self.episode = self.meta_get('season', ''), self.meta_get('episode', '')\n"
        "\t\t\tbookmark = self.check_bookmarks()\n"
        "\t\t\tif bookmark == 'cancel': return progress_media() if callable(progress_media) else None\n"
        "\t\t\tif not self.media_marked: self.media_watched_marker()\n"
        "\t\t\tkodi_utils.clear_local_bookmarks()\n"
        "\t\t\tkodi_utils.clear_property('script.trakt.ids')\n"
        "\t\texcept: pass\n"
        "\tdef check_bookmarks(self):\n"
        "\t\twatched_indicators = settings.watched_indicators()\n"
        "\t\tbookmarks = ws.get_bookmarks(watched_indicators, self.mediatype)\n"
        "\t\treturn 5\n"
        "\tdef media_watched_marker(self):\n"
        "\t\tself.media_marked = True\n"
        "\t\ttry:\n"
        "\t\t\tif self.current_point >= self.set_watched:\n"
        "\t\t\t\tif self.mediatype == 'movie': watched_params, watched_function = {\n"
        "\t\t\t\t\t'mode': 'mark_movie'\n"
        "\t\t\t\t\t}, ws.mark_movie\n"
        "\t\t\t\telse: watched_params, watched_function = {}, ws.mark_episode\n"
        "\t\t\t\treturn self.exec_task('media_watched', watched_function, watched_params)\n"
        "\t\texcept: pass\n"),
    'resources/lib/modules/episode_tools.py': (
        "def nextep_playback_info(meta):\n"
        "\tadjust_hours, current_date = settings.date_offset(), get_datetime()\n"
        "\treturn meta, 'error'\n"),
    'resources/lib/menus/seasons.py': (
        "class Episodes(BaseSeason):\n"
        "\tdef build_season_list(self, params):\n"
        "\t\tepisodes_data = season_episodes_meta(params['season'], show.meta, self.meta_user_info)\n"
        "\t\tfor item in episodes_data:\n"
        "\t\t\ttry:\n"
        "\t\t\t\turl_params = build_url({'mode': 'play_media'})\n"
        "\t\t\t\tprops = {'episode_type': item_get('episode_type'), 'watchedprogress': progress}\n"
        "\t\t\t\tif KODI_VERSION < 20: pass\n"
        "\t\t\t\telse:\n"
        "\t\t\t\t\tinfotag = info_tagger(listitem, episode_infodict(show.meta, **item))\n"
        "\t\t\t\t\tset_resumetime(resumetime, progress, infotag)\n"
        "\t\t\t\tself.append((url_params, listitem, False))\n"
        "\t\t\texcept: pass\n"),
    'resources/lib/menus/episodes.py': (
        "class Episodes:\n"
        "\tdef build_episode_content(self, position, ep_data):\n"
        "\t\ttry:\n"
        "\t\t\tdisplay = self._format_title(title, season, episode, ep_name, episode_date, unaired, ep_data_get('unwatched', False))\n"
        "\t\t\titem.update({'title': display})\n"
        "\t\texcept: pass\n"),
}


class Hooks(unittest.TestCase):
    def test_every_hook_lands_on_pov_6_12_04_and_compiles(self):
        entries = [e for e in runpy.run_path(str(PATCHES / 'patches_config.py'))['PATCH_CONFIG']
                   if e['id'].startswith('pov_episode_order')]
        self.assertEqual(len(entries), 13)    # 0.5.83: total_seasons
        self.assertTrue(all(e['optional'] and e['addon_id'] == 'plugin.video.pov' for e in entries))
        temp = Path(tempfile.mkdtemp(prefix='episode-order-'))
        for rel, body in POV.items():
            (temp / rel).parent.mkdir(parents=True, exist_ok=True)
            (temp / rel).write_text(body, encoding='utf-8')
        xbmc = types.ModuleType('xbmc')
        for index, name in enumerate(('LOGDEBUG', 'LOGINFO', 'LOGWARNING', 'LOGERROR')):
            setattr(xbmc, name, index)
        stubs = {'xbmc': xbmc,
                 'xbmcaddon': types.SimpleNamespace(Addon=lambda: types.SimpleNamespace(getSetting=lambda k: '')),
                 'xbmcvfs': types.SimpleNamespace(translatePath=lambda p: p),
                 'resources.libs.common': types.SimpleNamespace(
                     logging=types.SimpleNamespace(log=lambda *a, **k: None))}
        with mock.patch.dict(sys.modules, stubs):
            engine = load(WIZ / 'resources/libs/patch_engine.py', 'episode_order_engine')

            class Engine(engine.PatchEngine):
                @staticmethod
                def _resolve_paths(addon_id, filename):
                    return str(temp), str(temp / filename)

            first = Engine(entries).run()
        self.assertEqual((first['applied'], first['anchor_missing']), (13, 0), first)
        text = {rel: (temp / rel).read_text(encoding='utf-8') for rel in POV}
        for rel, t in text.items():
            compile(t, rel, 'exec')
        src = text['resources/lib/modules/sources.py']
        self.assertLess(src.index("params_get('custom_episode')"), src.index('pov_episode_order.apply(source)'))
        self.assertLess(src.index('pov_episode_order.apply(source)'), src.index("source.mediatype = 'episode'"))
        self.assertLess(src.index('pov_episode_order.stamp_meta(source, meta)'), src.index('expiry_times ='))
        player = text['resources/lib/modules/player.py']
        self.assertLess(player.index('pov_episode_order.no_resume'), player.index('bookmarks = ws.get_bookmarks'))
        self.assertLess(player.index("if bookmark == 'cancel': pov_episode_order.unpublish()"),
                        player.index("if bookmark == 'cancel': return progress_media()"))
        self.assertLess(player.index('pov_episode_order.part_watched'), player.index("if self.mediatype == 'movie'"))
        self.assertGreater(player.index('pov_episode_order.part_watched'), player.index('if self.current_point >= self.set_watched'))
        seasons = text['resources/lib/menus/seasons.py']
        self.assertLess(seasons.index('pov_episode_order.expand'), seasons.index('for item in episodes_data:'))
        self.assertLess(seasons.index('pov_episode_order.part_url'), seasons.index('props = {'))
        self.assertGreater(seasons.index('pov_episode_order.stamp(infotag'), seasons.index('set_resumetime('))
        nxt = text['resources/lib/modules/episode_tools.py']
        self.assertLess(nxt.index('pov_episode_order.next_part(meta)'), nxt.index('adjust_hours, current_date'))


if __name__ == '__main__':
    unittest.main()
