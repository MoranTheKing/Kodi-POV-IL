"""Wizard 0.5.83: seasons TMDb cut otherwise than the release (season_order.json; pov_episode_order for POV,
umbrella_release for Umbrella; tools/season_order_build.py).

A viewer, 9 Dec 2026: "why is there no Lupin season 4 in POV? Stremio has it". TMDb: S1 = Netflix's Parts 1+2, S2 =
Part 3, S3 = Part 4; IMDb, Torrentio and the files: S1..S4 -- POV and Umbrella searched TMDb's S03E01 and got Part 3.
"""
import datetime
import importlib.util
import json
import runpy
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / 'plugin.program.kodipovilwizard/resources/libs/patches'


def load(path, name, modules=None):
    with mock.patch.dict(sys.modules, modules or {}):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


eo = load(PATCHES / 'pov_episode_order.py', 'povil_episode_order_seasons_under_test')
ur = load(PATCHES / 'umbrella_release.py', 'povil_umbrella_release_under_test', {'pov_episode_order': eo})
LUPIN = 96677


class Release(unittest.TestCase):
    def test_lupin(self):
        self.assertEqual(eo.release(LUPIN, 3, 1), [(4, 1)])               # Part 4
        self.assertEqual(eo.release(LUPIN, '3', '8'), [(4, 8)])
        self.assertEqual(eo.release(LUPIN, 2, 7), [(3, 7)])               # Part 3
        self.assertEqual(eo.release(LUPIN, 1, 6), [(2, 1)])               # Part 2
        self.assertIsNone(eo.release(LUPIN, 1, 5))                        # Part 1: the same numbers
        self.assertIsNone(eo.release(LUPIN, 3, 9))                        # not aired / not there

    def test_the_two_part_table_first(self):
        data = {'1668': {'6': {'16': [17]}}}
        moved = {'1668': {'6': {'16': [7, 1]}}, '5': {'1': {'1': [2, 1]}}}
        self.assertEqual(eo.release(1668, 6, 16, data, moved), [(6, 17)])
        self.assertEqual(eo.release(5, 1, 1, data, moved), [(2, 1)])
        for bad in ({'5': {'1': {'1': []}}}, {'5': {'1': {'1': ['x', 1]}}}, {'5': {'1': {'1': 7}}}):
            self.assertIsNone(eo.release(5, 1, 1, {}, bad), bad)
        self.assertIsNone(eo.release('x', 1, 1, {}, moved))

    def test_the_table_file(self):
        shows = eo.seasons(str(PATCHES / 'season_order.json'))
        self.assertIn(str(LUPIN), shows)
        with open(PATCHES / 'episode_order.json', encoding='utf-8') as f:
            two_parts = json.load(f)['shows']
        for tmdb, seasons in shows.items():
            self.assertNotIn(tmdb, two_parts, tmdb)                   # one table per series
            targets = []
            for season, episodes in seasons.items():
                for episode, rel in episodes.items():
                    self.assertTrue(int(season) > 0 and int(episode) > 0, (tmdb, season, episode))
                    self.assertTrue(isinstance(rel, list) and len(rel) == 2 and all(type(x) is int and x > 0 for x in rel),
                                    (tmdb, season, episode, rel))
                    self.assertNotEqual([int(season), int(episode)], rel, (tmdb, season, episode))
                    targets.append((int(season), int(episode), tuple(rel)))
            targets.sort()
            releases = [t[2] for t in targets]
            self.assertEqual(releases, sorted(releases), tmdb)           # the order kept
            self.assertEqual(len(set(releases)), len(releases), tmdb)    # one file number, one episode

    def test_the_search_of_pov(self):
        source = types.SimpleNamespace(tmdb_id=LUPIN, season=3, episode=1, custom_season=None, custom_episode=None,
                                       params={})
        eo.apply(source)
        self.assertEqual((source.custom_season, source.custom_episode, source.povil_part), (4, 1, None))
        own = types.SimpleNamespace(tmdb_id=LUPIN, season=3, episode=1, custom_season=3, custom_episode=1, params={})
        eo.apply(own)                                                   # POV's own episode group: left as it is
        self.assertEqual((own.custom_season, own.custom_episode), (3, 1))

    def test_show_packs_up_to_the_release_last_season(self):
        # the reviewer: TMDb's 3 seasons kept CocoScrapers' "S01-S04" packs from Part 4's search
        self.assertEqual(eo.total_seasons(LUPIN, 3, 4), 4)
        self.assertEqual(eo.total_seasons(str(LUPIN), '3', '2'), 4)
        self.assertEqual(eo.total_seasons(LUPIN, 7, 4), 7)
        self.assertEqual(eo.total_seasons(1399, 8, 8), 8)                   # not in the table: as it was
        self.assertEqual(eo.total_seasons(1399, '', 1), '')
        self.assertEqual(eo.total_seasons('x', 3, 1), 3)
        self.assertEqual(eo.total_seasons(LUPIN, '', None), '')              # a film of the same number

    def test_the_total_seasons_hook(self):
        logging = types.SimpleNamespace(log=lambda *a, **k: None)
        stubs = {'xbmc': types.SimpleNamespace(LOGDEBUG=0, LOGINFO=1, LOGWARNING=2, LOGERROR=3),
                 'xbmcaddon': types.SimpleNamespace(), 'xbmcvfs': types.SimpleNamespace(),
                 'resources.libs.common': types.SimpleNamespace(logging=logging)}
        eng = load(ROOT / 'plugin.program.kodipovilwizard/resources/libs/patch_engine.py', 'povil_engine_total', stubs)
        e = eng.PatchEngine.__new__(eng.PatchEngine)
        cfg = {p['id']: p for p in runpy.run_path(str(PATCHES / 'patches_config.py'))['PATCH_CONFIG']}
        p = cfg['pov_episode_order_total_seasons']
        self.assertEqual((p['addon_id'], p['optional']), ('plugin.video.pov', True))
        text, _c, status = e._apply_single_patch(CLASS_BUILD, dict(p), '\n')
        self.assertEqual(status, 'applied')
        self.assertEqual(e._apply_single_patch(text, dict(p), '\n')[2], 'skipped_current')
        scope = {}
        with mock.patch.dict(sys.modules, {'pov_episode_order': eo,
                                           'xbmcvfs': types.SimpleNamespace(translatePath=lambda v: '')}), \
                mock.patch.object(sys, 'path', list(sys.path)):
            exec(compile(text, 'sources', 'exec'), scope)
            lupin = types.SimpleNamespace(tmdb_id=LUPIN, season=3, custom_season=4, mediatype='episode')
            other = types.SimpleNamespace(tmdb_id=1399, season=8, custom_season=None, mediatype='episode')
            self.assertEqual(scope['MetaBuilder']().build(lupin, {'total_seasons': 3})['search_info']['total_seasons'], 4)
            self.assertEqual(scope['MetaBuilder']().build(other, {'total_seasons': 8})['search_info']['total_seasons'], 8)

    def test_the_numbers_for_moransubs(self):
        props = {}
        win = types.SimpleNamespace(setProperty=props.__setitem__, clearProperty=lambda k: props.pop(k, None))
        with mock.patch.dict(sys.modules, {'xbmcgui': types.SimpleNamespace(Window=lambda _id: win)}):
            eo.publish({'mediatype': 'episode', 'tmdb_id': LUPIN, 'season': 3, 'episode': 1, 'custom_season': 4,
                        'custom_episode': 1})
        self.assertEqual(props[eo.RELEASE_PROPERTY], '96677|3|1|4|1')


class Umbrella(unittest.TestCase):
    def data(self, season, episode, **more):
        return dict({'tvshowtitle': 'Lupin', 'imdb': 'tt2531336', 'season': str(season), 'episode': str(episode)},
                    **more)

    def test_searched_by_the_release_numbers(self):
        data = self.data(3, 1)
        got = ur.variants(str(LUPIN), data, [data])
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0]['season'], got[0]['episode'], got[0]['_scrape_tmdb'], got[0]['_scrape_convention'],
                          got[0]['_scrape_total_seasons'], got[0]['tvshowtitle']),
                         ('4', '1', str(LUPIN), ur.CONVENTION, 4, 'Lupin'))
        self.assertEqual((data['season'], data['episode']), ('3', '1'))              # the asked episode untouched

    def test_left_as_umbrella_has_it(self):
        data = self.data(1, 5)
        self.assertEqual(ur.variants(str(LUPIN), data, [data]), [data])               # the same numbers
        moved = self.data(3, 1)
        own = [dict(moved, season='9')]                                               # Umbrella mapped it itself
        self.assertIs(ur.variants(str(LUPIN), moved, own), own)
        self.assertEqual(ur.variants(str(LUPIN), moved, [moved], 'true'), [moved])   # a typed search
        self.assertEqual(ur.variants('', moved, [moved]), [moved])
        film = {'title': 'Film', 'year': '2021'}
        self.assertEqual(ur.variants('603', film, [film]), [film])

    def test_the_two_part_table_one_number_only(self):
        with open(PATCHES / 'episode_order.json', encoding='utf-8') as f:
            friends = json.load(f)['shows']['1668']['6']
        single = next(e for e, rel in friends.items() if len(rel) == 1)
        merged = next(e for e, rel in friends.items() if len(rel) == 2)
        data = self.data(6, single, tvshowtitle='Friends')
        got = ur.variants('1668', data, [data])
        self.assertEqual((got[0]['season'], got[0]['episode']), ('6', str(friends[single][0])))
        self.assertNotIn('_scrape_total_seasons', got[0])
        both = self.data(6, merged, tvshowtitle='Friends')
        self.assertEqual(ur.variants('1668', both, [both]), [both])                  # POV's alone, part by part

    def test_a_pack_resolves_the_release_file(self):
        item = {'scrape_convention': ur.CONVENTION, 'scrape_season': '4', 'scrape_episode': '1', 'scrape_tmdb': '96677'}
        self.assertEqual(ur.coordinates(item, '4', '1'), ('4', '1'))
        self.assertEqual(ur.coordinates(dict(item, scrape_convention='anthology'), '8', '3'), ('8', '3'))
        self.assertEqual(ur.coordinates({}, '3', '1'), ('3', '1'))

    def test_the_numbers_for_moransubs(self):
        props = {}
        win = types.SimpleNamespace(setProperty=props.__setitem__, clearProperty=lambda k: props.pop(k, None))
        with mock.patch.dict(sys.modules, {'xbmcgui': types.SimpleNamespace(Window=lambda _id: win)}):
            ur.publish(types.SimpleNamespace(media_type='episode', tmdb='96677', season='3', episode='1'))
            self.assertEqual(props[eo.RELEASE_PROPERTY], '96677|3|1|4|1')
            ur.publish(types.SimpleNamespace(media_type='episode', tmdb='96677', season='1', episode='5'))
            self.assertNotIn(eo.RELEASE_PROPERTY, props)
            ur.publish(types.SimpleNamespace(media_type='episode', tmdb='96677', season='2', episode='3'))
            ur.unpublish()
            self.assertNotIn(eo.RELEASE_PROPERTY, props)


# POV 6.12.06 / 6.12.08 sources.MetaBuilder.build, the lines the total-seasons hook stands by
CLASS_BUILD = ("class MetaBuilder:\n"
               "\tdef build(self, source, meta):\n"
               "\t\tsearch_info = {\n"
               "\t\t\t'total_seasons': meta.get('total_seasons', ''),\n"
               "\t\t\t'season': source.custom_season or source.season,\n"
               "\t\t}\n"
               "\t\tmeta.update({\n"
               "\t\t\t'search_info': search_info, 'mediatype': source.mediatype,\n"
               "\t\t})\n"
               "\t\treturn meta\n")


# Umbrella 6.8.04, the lines the hooks stand by
SOURCES = ("class Sources:\n"
           "\tdef getEpisodeSource(self, imdb, season, episode, data, source, call, pack):\n"
           "\t\tfrom resources.lib.modules.episode_mapping import scrape_variants\n"
           "\t\tvariants = [data] if self.custom_query == 'true' else scrape_variants(getattr(self, 'scrape_tmdb', ''), data)\n"
           "\t\treturn variants\n"
           "\n"
           "\tdef sourcesResolve(self, item, meta, season, episode, source_coordinates):\n"
           "\t\tif True:\n"
           "\t\t\tseason, episode = source_coordinates(item, meta if isinstance(meta, dict) else {}, season, episode)\n"
           "\t\t\treturn season, episode\n")
PLAYER = ("class Player:\n"
          "\tdef play_source(self):\n"
          "\t\ttry:\n"
          "\t\t\ttry:\n"
          "\t\t\t\tbookmark = Bookmarks()\n"
          "\t\t\texcept: pass\n"
          "\t\t\tself.keepAlive()\n"
          "\t\texcept: pass\n")


class Hooks(unittest.TestCase):
    IDS = ('umbrella_release_variants', 'umbrella_release_coordinates', 'umbrella_release_publish',
           'umbrella_release_unpublish')

    def test_the_hooks_stand_where_they_must(self):
        logging = types.SimpleNamespace(log=lambda *a, **k: None)
        stubs = {'xbmc': types.SimpleNamespace(LOGDEBUG=0, LOGINFO=1, LOGWARNING=2, LOGERROR=3),
                 'xbmcaddon': types.SimpleNamespace(), 'xbmcvfs': types.SimpleNamespace(),
                 'resources.libs.common': types.SimpleNamespace(logging=logging)}
        eng = load(ROOT / 'plugin.program.kodipovilwizard/resources/libs/patch_engine.py', 'povil_engine_release', stubs)
        e = eng.PatchEngine.__new__(eng.PatchEngine)
        cfg = {p['id']: p for p in runpy.run_path(str(PATCHES / 'patches_config.py'))['PATCH_CONFIG']}
        texts = {'resources/lib/modules/sources.py': SOURCES, 'resources/lib/modules/player.py': PLAYER}
        for pid in self.IDS:
            p = cfg[pid]
            self.assertEqual((p['addon_id'], p['optional']), ('plugin.video.umbrella', True), pid)
            for newline in ('\n', '\r\n'):
                status = e._apply_single_patch(texts[p['target_file']].replace('\n', newline), dict(p), newline)[2]
                self.assertEqual(status, 'applied', (pid, repr(newline)))
            texts[p['target_file']] = e._apply_single_patch(texts[p['target_file']], dict(p), '\n')[0]
        sources, player = texts['resources/lib/modules/sources.py'], texts['resources/lib/modules/player.py']
        for name, text in texts.items():
            compile(text, name, 'exec')
        self.assertLess(sources.index('scrape_variants(getattr'), sources.index('umbrella_release.variants('))
        self.assertLess(sources.index('umbrella_release.variants('), sources.index('return variants'))
        self.assertLess(sources.index('= source_coordinates('), sources.index('umbrella_release.coordinates('))
        self.assertLess(player.index('umbrella_release.publish(self)'), player.index('bookmark = Bookmarks()'))
        self.assertLess(player.index('self.keepAlive()'), player.index('umbrella_release.unpublish()'))
        scope = {}
        with mock.patch.dict(sys.modules, {'umbrella_release': ur,
                                           'xbmcvfs': types.SimpleNamespace(translatePath=lambda v: '')}), \
                mock.patch.object(sys, 'path', list(sys.path)):
            exec(sources, scope)
            owner = types.SimpleNamespace(custom_query='false', scrape_tmdb='96677')
            data = {'season': '3', 'episode': '1'}
            with mock.patch.dict(sys.modules, {'resources.lib.modules.episode_mapping': types.SimpleNamespace(
                    scrape_variants=lambda tmdb, d: [d])}):
                got = scope['Sources'].getEpisodeSource(owner, 'tt', '3', '1', data, 's', None, False)
            self.assertEqual((got[0]['season'], got[0]['episode']), ('4', '1'))
            item = {'scrape_convention': ur.CONVENTION, 'scrape_season': '4', 'scrape_episode': '1'}
            got = scope['Sources'].sourcesResolve(owner, item, {}, '3', '1', lambda i, m, s, e: ('4', '3'))
            self.assertEqual(got, ('4', '1'))                      # Umbrella's own rule kept TMDb's episode


class Build(unittest.TestCase):
    sob = load(ROOT / 'tools/season_order_build.py', 'povil_season_order_build_under_test')

    def test_pairing_by_air_date(self):
        d = datetime.date

        def eps(rows):
            return [(s, e, d(*day)) for s, e, day in rows]
        tmdb = eps([(1, 1, (2021, 1, 8)), (1, 2, (2021, 1, 8)), (1, 3, (2021, 6, 11)), (2, 1, (2023, 10, 5))])
        imdb = eps([(1, 1, (2021, 1, 8)), (1, 2, (2021, 1, 8)), (2, 1, (2021, 6, 11)), (3, 1, (2023, 10, 5))])
        self.assertEqual(self.sob.pair(tmdb, imdb), {'1': {'3': [2, 1]}, '2': {'1': [3, 1]}})
        self.assertIsNone(self.sob.pair(tmdb, imdb[:3]))                       # another count
        late = imdb[:3] + [(3, 1, d(2023, 10, 9))]
        self.assertIsNone(self.sob.pair(tmdb, late))                          # aired days apart: not the same
        self.assertIsNone(self.sob.pair(tmdb, tmdb))                          # nothing moved

    def test_too_few_episodes_not_asked_further(self):
        show = {'external_ids': {'imdb_id': 'tt1'}, 'seasons': [{'season_number': 0, 'episode_count': 30},
                                                               {'season_number': 1, 'episode_count': 7}]}
        client = types.SimpleNamespace(tmdb=lambda *a, **k: show)
        asked = []
        old, self.sob._json = self.sob._json, lambda *a, **k: asked.append(a)
        try:
            self.assertEqual(self.sob.show_moves(client, 5, datetime.date(2026, 12, 10)),
                             ('too few episodes', None))                # specials are not counted
        finally:
            self.sob._json = old
        self.assertEqual(asked, [])                                      # Cinemeta not asked

    def test_evidence_at_numbers_one_numbering_lacks(self):
        # Foyle's War: TMDb's 9 series, the release's 8 (TMDb's S4 + S5 are the release's S4)
        tmdb = [(1, 4), (2, 4), (3, 4), (4, 2), (5, 2), (6, 3), (7, 3), (8, 3), (9, 3)]
        release = [(1, 4), (2, 4), (3, 4), (4, 4), (5, 3), (6, 3), (7, 3), (8, 3)]
        moved = {'5': {'1': [4, 3], '2': [4, 4]}}
        for s in (6, 7, 8, 9):
            moved[str(s)] = {str(e): [s - 1, e] for e in (1, 2, 3)}
        # S08E03 is TMDb's S8E3 too; S05E03 only the release has, S09E03 only TMDb
        release_pts, tmdb_pts = self.sob.evidence_points(moved, tmdb, release)
        self.assertEqual(release_pts, [(5, 3), (4, 4), (4, 3)])                  # the last first
        self.assertEqual(tmdb_pts, [(9, 3), (9, 2), (9, 1)])
        # every moved number in both numberings: no evidence
        swap = {'1': {'2': [1, 3], '3': [1, 2]}}
        self.assertEqual(self.sob.evidence_points(swap, [(1, 4)], [(1, 4)]), ([], []))

    def _moves(self, release_named, tmdb_named, newest_without_files=False, refused=()):
        # TMDb: 2 seasons of 4; the release (Cinemeta): one season of 8 (Florida Man Murders' shape)
        d = datetime.date
        days = [d(2024, 1, 1) + datetime.timedelta(days=7 * i) for i in range(8)]
        show = {'name': 'X', 'external_ids': {'imdb_id': 'tt1'},
                'seasons': [{'season_number': 1, 'episode_count': 4}, {'season_number': 2, 'episode_count': 4}]}
        seasons = {n: {'episodes': [{'episode_number': e, 'air_date': days[(n - 1) * 4 + e - 1].isoformat()}
                                    for e in (1, 2, 3, 4)]} for n in (1, 2)}

        def tmdb(path, **_k):
            return seasons[int(path.rsplit('/', 1)[1])] if '/season/' in path else show

        def fetch(url, _pace):
            if any(url.endswith(':%d:%d.json' % point) for point in refused):
                raise RuntimeError('no answer')                                # Torrentio's 429, three times
            if 'cinemeta' in url:
                return {'meta': {'videos': [{'season': 1, 'episode': i + 1, 'released': days[i].isoformat()}
                                            for i in range(8)]}}
            if url.endswith(':1:8.json'):
                if newest_without_files:
                    return {'streams': []}
                return {'streams': [{'title': 'X.S01E08.1080p'}] * release_named + [{'title': 'X.1080p'}]}
            if url.endswith(':1:7.json') and newest_without_files:
                return {'streams': [{'title': 'X.S01E07.1080p'}] * release_named}
            if url.endswith(':2:4.json'):
                return {'streams': [{'title': 'X.S02E04.720p'}] * tmdb_named}
            if 'torrentio' in url:
                return {'streams': []}                                         # no files for the others
            raise AssertionError(url)
        old, self.sob._json = self.sob._json, fetch
        try:
            return self.sob.show_moves(types.SimpleNamespace(tmdb=tmdb), 5, d(2026, 12, 10))
        finally:
            self.sob._json = old

    def test_kept_only_when_more_files_follow_the_release(self):
        status, record = self._moves(5, 1)
        self.assertEqual(status, 'kept')
        self.assertEqual(record['map'], {'2': {'1': [1, 5], '2': [1, 6], '3': [1, 7], '4': [1, 8]}})
        self.assertEqual(record['files'], "5 of 6 named S01E08, TMDb's 1 of 1 named S02E04")
        self.assertEqual(self._moves(3, 8)[0], 'files follow TMDb')            # Foyle's War: 3 against 8
        self.assertEqual(self._moves(5, 5)[0], 'files follow TMDb')
        self.assertEqual(self._moves(2, 0)[0], 'files not named so')
        status, record = self._moves(4, 0, newest_without_files=True)  # aired this week: no files yet
        self.assertEqual((status, record['files']), ('kept', "4 of 4 named S01E07, TMDb's 0 of 0 named S02E04"))
        status, record = self._moves(4, 0, newest_without_files=True, refused=[(1, 8), (2, 4)])
        self.assertEqual((status, record['files']), ('kept', "4 of 4 named S01E07, TMDb's 0 of 0 named S02E03"))
        with self.assertRaises(RuntimeError):                          # none answered: skipped, asked again later
            self._moves(4, 0, refused=[(1, 8), (1, 7), (1, 6)])

    def test_files_named_by_the_numbers(self):
        streams = [{'title': 'Lupin.S04E01.Chapter.1.2160p'}, {'title': 'Lupin 4x01 ITA'}, {'title': 'Lupin S04E10'},
                   {'title': 'Lupin.S04E011'}, {'title': 'Lupin.S03E01'}, {'title': 'Lupin S04 E01 1080p'}]
        self.assertEqual(self.sob.named(streams, 4, 1), 3)


if __name__ == '__main__':
    unittest.main()
