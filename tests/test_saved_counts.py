"""Personal counters use the provider's own response and local profile only."""
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

PATCHES = Path(__file__).resolve().parents[1] / 'plugin.program.kodipovilwizard/resources/libs/patches'


def load(name):
    spec = importlib.util.spec_from_file_location('test56_' + name, PATCHES / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


counts = load('povil_saved_counts')
merge = load('pov_my_lists')
mdb = load('pov_mdblist_patch_logic')


class SavedCounts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'QA + #'
        self.root.mkdir()
        self.owner = 'a'
        self.plugin = NS(setProperty=Mock(), _povil_rtl_state={'active': True})
        self.guard = NS(active_policy=lambda: None)
        self.settings = NS(paginate=lambda: True, page_limit=lambda: 2)
        modules = NS(kodi_utils=NS(get_setting=lambda *a: self.owner, argv1=lambda: 7), settings=self.settings)
        env = patch.dict(sys.modules, {
            'modules': modules, 'modules.kodi_utils': modules.kodi_utils,
            'xbmcplugin': self.plugin, 'profile_age_guard': self.guard,
            'xbmcvfs': NS(translatePath=lambda s: str(self.root / s.rstrip('/').split('.')[-1])),
            'povil_saved_counts': counts, 'pov_mdblist_patch_logic': mdb})
        env.start()
        self.addCleanup(env.stop)
        counts.start_trakt_list()

    def db(self, addon, name):
        folder = self.root / addon
        folder.mkdir(exist_ok=True)
        db = sqlite3.connect(folder / (name + '.db'))
        self.addCleanup(db.close)
        return db

    def menu(self, addon, query, urls):
        items = [(f'plugin://plugin.video.{addon}/?{url}', Mock(getLabel=lambda: 'Title'), True) for url in urls]
        counts.decorate(self.plugin, 7, addon, query, items)
        return [li.setLabel.call_args[0][0] if li.setLabel.called else '' for _, li, _ in items]

    def test_pov_add_remove_empty_and_mixed_kinds(self):
        db = self.db('pov', 'watched')
        db.execute('CREATE TABLE favorites(db_type TEXT, tmdb_id TEXT, UNIQUE(db_type,tmdb_id))')
        urls = ['mode=build_tvshow_list&action=favorites_tvshows', 'mode=build_movie_list&action=favorites_movies']
        def menu():
            return self.menu('pov', '?mode=navigator.favorites', urls)
        self.assertEqual(menu(), ['Title   ·   0', 'Title   ·   0'])
        with db:
            db.executemany("INSERT OR IGNORE INTO favorites VALUES(?,?)",
                           [('tvshow', '1'), ('movie', '1'), ('tvshow', '1'), ('tvshow', '2'), ('episode', '8')])
        self.assertEqual(menu(), ['Title   ·   2', 'Title   ·   1'])
        counts.decorate(self.plugin, 7, 'pov', urls[0], [])
        self.plugin.setProperty.assert_called_once_with(7, 'povil.saved', '2')
        with db:
            db.execute("DELETE FROM favorites WHERE tmdb_id='2'")
        self.assertEqual(menu(), ['Title   ·   1', 'Title   ·   1'])
        db.execute('BEGIN EXCLUSIVE')
        self.assertEqual(menu(), ['', ''])
        db.rollback()
        self.guard.active_policy = lambda: {'age': 9}
        self.assertEqual(menu(), ['', ''])

    def test_umbrella_tables_are_separate(self):
        db = self.db('umbrella', 'favourites')
        with db:
            for table, n in [('tvshows', 37), ('movies', 4), ('episode', 12)]:
                db.execute('CREATE TABLE ' + table + '(id TEXT UNIQUE, items TEXT)')
                db.executemany('INSERT INTO ' + table + ' VALUES(?, ?)', [(i, 'ignored') for i in range(n)])
        self.assertEqual(self.menu('umbrella', 'action=favouriteNavigator',
                                   ['action=getFavourites' + s for s in ('TVShows', 'Movies', 'Episodes')]),
                         ['Title   ·   37', 'Title   ·   4', 'Title   ·   12'])

    def test_umbrella_synced_and_unavailable(self):
        for name, url in [('traktSync', 'action=tvshows&url=traktwatchlist'),
                          ('mdbSync', 'action=mdbUserWatchListTVShows')]:
            db = self.db('umbrella', name)
            def read():
                return self.menu('umbrella', 'action=mytvNavigator', [url])
            db.execute('CREATE TABLE shows_watchlist(id TEXT)')
            db.execute('CREATE TABLE service(setting TEXT, value TEXT)')
            self.assertEqual(read(), [''])
            with db:
                db.execute("INSERT INTO service VALUES('last_watchlisted_at', '123')")
                db.execute("INSERT INTO shows_watchlist VALUES('1')")
            self.assertEqual(read(), ['Title   ·   1'])

    def test_trakt_missing_page_replaced_cache_and_owner(self):
        db = self.db('pov', 'traktcache')
        db.execute('CREATE TABLE trakt_data(id TEXT UNIQUE, data TEXT)')
        key = 'trakt_favorites_tvshow'
        def store(n):
            counts.trakt_page('/users/me/favorites/shows', {
                'X-Pagination-Item-Count': '503', 'X-Pagination-Page-Count': '3'}, [0] * 250)
            with db:
                db.execute('INSERT OR REPLACE INTO trakt_data VALUES(?, ?)', (key, '[]'))
                counts.remember_trakt(db.cursor(), key, [0] * n)
        def read():
            return self.menu('pov', 'mode=navigator.trakt_favorites',
                             ['mode=build_tvshow_list&action=trakt_favorites'])
        store(253)
        self.assertEqual(read(), [''])
        store(503)
        self.assertEqual(read(), ['Title   ·   503'])
        self.owner = 'b'
        self.assertEqual(read(), [''])
        self.owner = 'a'
        with db:
            db.execute('INSERT OR REPLACE INTO trakt_data VALUES(?, ?)', (key, '[]'))
        self.assertEqual(read(), [''])
        with db:
            db.execute('DELETE FROM trakt_data WHERE id=?', (key,))
        self.assertEqual(read(), [''])
        counts.trakt_page('/users/me/favorites/shows', {'X-Pagination-Item-Count': '0',
                          'X-Pagination-Page-Count': '0'}, [])
        self.assertEqual(read(), ['Title   ·   0'])

    def test_mdb_collection_parent_ids_and_revocation(self):
        db = self.db('pov', 'mdblcache')
        db.execute('CREATE TABLE mdbl_data(id TEXT UNIQUE, data TEXT)')
        epoch = 'v3:' + counts._scope('mdbl')
        data = {'shows': [{'show': {'ids': {'tmdb': 1}}}],
                'episodes': [{'show': {'ids': {'tmdb': i}}} for i in (1, 2, 2)] + [{'id': 45}]}
        with db:
            db.execute("INSERT INTO mdbl_data VALUES('povil_mdbl_cache_epoch', ?)", (epoch,))
            db.execute("INSERT INTO mdbl_data VALUES('mdbl_collection', ?)", (json.dumps(data),))
            counts.remember_mdbl(db.cursor(), 'mdbl_collection', data, epoch)
        def read():
            return self.menu('pov', 'mode=navigator.my_content',
                             ['mode=build_tvshow_list&action=mdblist_collection'])
        self.assertEqual(read(), ['Title   ·   2'])
        self.owner = ''
        self.assertEqual(read(), [''])

    def test_merged_count_precedes_page_slice_and_excludes_duplicates(self):
        def source(a, b):
            return lambda *_: ([{'id': a}, {'id': b}], 1)
        sources = [(source(1, 2), 'mdblist_collection'), (source(2, 3), 'mdblist_watchlist')]
        with patch.object(counts, '_totals', return_value={1: 2, 2: 2}):
            first, pages = merge._merge_recent(sources, 'shows', 1)
            self.assertEqual((len(first), pages), (2, 2))
            self.plugin.setProperty.assert_called_once_with(7, 'povil.saved', '3')
            self.plugin.setProperty.reset_mock()
            sources[0] = (lambda *_: ([], 0), 'mdblist_collection')
            merge._merge_recent(sources, 'shows', 1)
            self.plugin.setProperty.assert_not_called()

    def test_cached_menu_reads_one_live_setting_when_provider_is_absent(self):
        expected = counts._scope('mdbl')
        del sys.modules['modules.kodi_utils']
        setting = Mock(return_value=self.owner)
        addon = Mock(return_value=NS(getSetting=setting))
        sys.modules['xbmcaddon'] = NS(Addon=addon)
        self.assertEqual(counts._scope('mdbl'), expected)
        addon.assert_called_once_with('plugin.video.pov')
        setting.assert_called_once_with('mdblist.token')
        setting.return_value = 'changed'
        self.assertNotEqual(counts._scope('mdbl'), expected)
        setting.return_value = ''
        self.assertIsNone(counts._scope('trakt'))
        setting.assert_called_with('trakt_user')
        self.assertNotIn('modules.kodi_utils', sys.modules)

    def test_master_profile_child_flag_without_guard_import(self):
        del sys.modules['profile_age_guard']
        sys.modules['xbmcvfs'] = NS(translatePath=lambda url: str(self.root))
        sys.modules['xbmc'] = NS(getCondVisibility=lambda query: True)
        self.assertTrue(counts._restricted())
        sys.modules['xbmc'] = NS(getCondVisibility=lambda query: False)
        self.assertFalse(counts._restricted())
        (self.root / 'povil.child-profile').touch()
        self.assertTrue(counts._restricted())

    def test_route_fields_cannot_be_injected_in_a_translated_label(self):
        params = counts._params('?mode=build_tvshow_list&name=abc%26action%3Dother&action=favorites%5Ftvshows')
        self.assertEqual(counts.route('pov', params), ('pov', 'tvshow', 'tvshow'))
        self.assertEqual(counts._params('action=tvshows&action=movies'), {})

    def test_public_routes_do_not_open_a_database(self):
        with patch.object(counts, '_read', side_effect=AssertionError) as reader:
            counts.decorate(self.plugin, 7, 'pov', '?mode=build_movie_list&action=trakt_trending', [])
            counts.decorate(self.plugin, 7, 'umbrella', '?action=tvshows&url=popular', [])
            reader.assert_not_called()
            self.plugin.setProperty.assert_not_called()
