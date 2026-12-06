"""Wizard 0.5.69: what else POV 6.12.04 changed under the build (a full audit of 6.12.02 -> 6.12.04, 6 Dec 2026).

movie_meta / tvshow_meta now take the list item itself ({'id': tmdb} or {'movie'|'show': {'ids': ...}}) instead of
(id_type, id); the Trakt rows lost 'media_ids'; the local favourites read 'id'; the "clear progress" route is
erase_bookmark; AllDebrid / Premiumize answer None for an expired account; the Trakt manager read i['movie'] on
every item of a personal list; the search menu gained an English line.
"""
import importlib.util
import pathlib
import runpy
import sys
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATCHES = ROOT / 'plugin.program.kodipovilwizard/resources/libs/patches'
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))


def load(name, extra=None):
    with mock.patch.dict(sys.modules, extra or {}):
        spec = importlib.util.spec_from_file_location('povil_shapes_' + name, PATCHES / (name + '.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


def new_metadata():
    def movie_meta(media_obj, user_info, current_date):
        return {}

    def tvshow_meta(media_obj, user_info, current_date):
        return {}
    return types.SimpleNamespace(movie_meta=movie_meta, tvshow_meta=tvshow_meta)


def old_metadata():
    def movie_meta(id_type, media_id, user_info, current_date):
        return {}

    def tvshow_meta(id_type, media_id, user_info, current_date):
        return {}
    return types.SimpleNamespace(movie_meta=movie_meta, tvshow_meta=tvshow_meta)


def host(metadata):
    indexers = types.ModuleType('indexers')
    indexers.metadata = metadata
    return {'indexers': indexers, 'indexers.metadata': metadata}


class MyListsItems(unittest.TestCase):
    """My lists and the build's own Top 10 were empty rows on 6.12.04."""

    def setUp(self):
        self.lists = load('pov_my_lists')

    def test_the_build_top_10_gives_items_on_6_12_04(self):
        instance = types.SimpleNamespace(action='povil_community_movies')
        with mock.patch.object(self.lists, 'community_ids', return_value=[603, 680]), \
                mock.patch.dict(sys.modules, host(new_metadata())):
            self.assertTrue(self.lists._community(instance))
        self.assertEqual(instance.list, [{'id': 603}, {'id': 680}])

    def test_an_older_pov_keeps_the_bare_ids(self):
        instance = types.SimpleNamespace(action='povil_community_tvshows')
        with mock.patch.object(self.lists, 'community_ids', return_value=[1399]), \
                mock.patch.dict(sys.modules, host(old_metadata())):
            self.lists._community(instance)
        self.assertEqual((instance.list, instance.id_type), ([1399], 'tmdb_id'))

    def test_trakt_rows_in_either_shape(self):
        self.assertEqual(self.lists._trakt_ids({'media_ids': {'tmdb': 1}}), {'tmdb': 1})
        self.assertEqual(self.lists._trakt_ids({'movie': {'ids': {'tmdb': 2}}, 'collected_at': 'x'}), {'tmdb': 2})
        self.assertEqual(self.lists._trakt_ids({'show': {'ids': {'tmdb': 3}}}), {'tmdb': 3})
        self.assertEqual(self.lists._trakt_ids({'title': 'no ids'}), {})

    def test_the_merged_trakt_list_reads_6_12_04_rows_and_builds_their_shape(self):
        rows = [{'movie': {'ids': {'tmdb': 603}}}, {'movie': {'ids': {'tmdb': 603}}}, {'movie': {'ids': {'tmdb': 680}}}]
        fetch = lambda media_type, page_no: (rows, 1)
        with mock.patch.object(self.lists, '_recent_merge_enabled', return_value=False):
            merged, pages = self.lists._merge_trakt(((fetch, 'trakt_collection'),), 'movies', 1)
        self.assertEqual(merged, [{'tmdb': 603}, {'tmdb': 680}])
        with mock.patch.dict(sys.modules, host(new_metadata())):
            self.assertEqual(self.lists._as_items(merged, 'movie', trakt=True),
                             [{'movie': {'ids': {'tmdb': 603}}}, {'movie': {'ids': {'tmdb': 680}}}])
            self.assertEqual(self.lists._as_items([{'tmdb': 1399}], 'tv', trakt=True), [{'show': {'ids': {'tmdb': 1399}}}])
        with mock.patch.dict(sys.modules, host(old_metadata())):
            self.assertEqual(self.lists._as_items(merged, 'movie', trakt=True), merged)

    def test_tmdb_and_mdblist_merges_become_items(self):
        fetch = lambda media_type, page_no: ([{'id': 11}, {'id': 12}, {'id': 11}], 1)
        merged, _pages = self.lists._merge_tmdb_or_mdblist(((fetch, 'tmdb_favorites'),), 'movie', 1)
        with mock.patch.dict(sys.modules, host(new_metadata())):
            self.assertEqual(self.lists._as_items(merged, 'movie'), [{'id': 11}, {'id': 12}])

    def test_without_pov_metadata_nothing_changes(self):
        with mock.patch.dict(sys.modules, {'indexers': None, 'indexers.metadata': None}):
            self.assertFalse(self.lists._host_takes_items())
            self.assertEqual(self.lists._as_items([1, 2], 'movie'), [1, 2])


class Favourites(unittest.TestCase):
    def test_the_favourites_hook_gives_both_keys(self):
        cfg = {p['id']: p for p in runpy.run_path(str(PATCHES / 'patches_config.py'))['PATCH_CONFIG']}
        patch = cfg['pov_local_favorites_recent']
        self.assertEqual(patch['marker'], '# WIZARD_POV_LOCAL_FAVORITES_RECENT_v3')
        self.assertIn("{'id': str(i['tmdb_id']), 'media_id': str(i['tmdb_id']), 'title': i['title']}", patch['hook'])


class SeasonPicker(unittest.TestCase):
    def run_picker(self, metadata):
        cw = load('pov_continue_watching')
        settings = types.SimpleNamespace(metadata_user_info=lambda: {'u': 1})
        utils = types.SimpleNamespace(notify_error=lambda: 'error')
        modules = types.ModuleType('modules')
        modules.kodi_utils, modules.settings = utils, settings
        picker = types.SimpleNamespace(select=lambda heading, items: -1)
        gui = types.SimpleNamespace(Dialog=lambda: picker)
        native = {'get_datetime': lambda: '2026-12-06', 'metadata': metadata}
        with mock.patch.dict(sys.modules, {'modules': modules, 'modules.kodi_utils': utils, 'modules.settings': settings,
                                           'xbmcgui': gui}):
            return cw.choose_season({'tmdb_id': '1399', 'title': 'x'}, native)

    def test_6_12_04_is_asked_with_the_item(self):
        calls = []

        def tvshow_meta(media_obj, user_info, current_date):
            calls.append(media_obj)
            return {'season_data': [{'season_number': 1, 'episode_count': 10, 'air_date': '2011-04-17'}]}
        self.run_picker(types.SimpleNamespace(tvshow_meta=tvshow_meta))
        self.assertEqual(calls, [{'id': '1399'}])

    def test_an_older_pov_is_asked_as_before(self):
        calls = []

        def tvshow_meta(id_type, media_id, user_info, current_date):
            calls.append((id_type, media_id))
            return {'season_data': [{'season_number': 1, 'episode_count': 10, 'air_date': '2011-04-17'}]}
        self.run_picker(types.SimpleNamespace(tvshow_meta=tvshow_meta))
        self.assertEqual(calls, [('tmdb_id', '1399')])


class ClearProgressEntry(unittest.TestCase):
    def test_the_6_12_04_route_is_dropped_after_a_mark(self):
        import test_pov_mark_at_once as at_once
        m = at_once.module()
        menu = [['[B]Options...[/B]', 'RunPlugin(plugin://plugin.video.pov/?mode=options_menu_choice&mediatype=movie&tmdb_id=27205)'],
                ['[B]Clear Progress[/B]', 'RunPlugin(plugin://plugin.video.pov/?mode=erase_bookmark&mediatype=movie&refresh=true&tmdb_id=27205)'],
                ['[B]Mark Watched POV[/B]', 'RunPlugin(plugin://plugin.video.pov/?mode=mark_movie&action=mark_as_watched&tmdb_id=27205&title=Film&year=2010)']]
        snap = {'items': [at_once.movie(menu=menu)], 'calls': [], 'created': 1.0}
        shown = m._marked(snap, [('movie', '27205', '', '', True, 1.0)])
        labels = [entry[0] for entry in m._op_value(shown['items'][0], 'L', 'addContextMenuItems')]
        self.assertNotIn('[B]Clear Progress[/B]', labels)


class ExpiredDebrid(unittest.TestCase):
    def setUp(self):
        fake = types.SimpleNamespace(log=lambda *a, **k: None, LOGWARNING=2, LOGINFO=1)
        self.toasts = load('pov_custom_debrid_toasts', {'xbmc': fake, 'xbmcaddon': types.SimpleNamespace(),
                                                         'xbmcgui': types.SimpleNamespace(), 'xbmcvfs': types.SimpleNamespace()})
        self.services = {s['name']: s for s in self.toasts.SERVICES}

    def client(self, info, days=None):
        return lambda: types.SimpleNamespace(account_info=lambda: info, days_remaining=lambda: days)

    def test_a_zero_premium_date_is_expired(self):
        ad, pm = self.services['AllDebrid'], self.services['Premiumize']
        self.assertTrue(self.toasts._expired_without_date(ad, self.client({'status': 'success', 'user': {'premiumUntil': 0}})))
        self.assertTrue(self.toasts._expired_without_date(pm, self.client({'status': 'success', 'premium_until': False})))

    def test_an_error_or_a_missing_field_stays_unknown(self):
        ad, pm = self.services['AllDebrid'], self.services['Premiumize']
        self.assertFalse(self.toasts._expired_without_date(ad, self.client({'status': 'error', 'error': {'code': 'AUTH_BAD_APIKEY'}})))
        self.assertFalse(self.toasts._expired_without_date(ad, self.client({'status': 'success', 'user': {}})))
        self.assertFalse(self.toasts._expired_without_date(pm, self.client({'status': 'error', 'message': 'x'})))
        self.assertFalse(self.toasts._expired_without_date(pm, self.client(None)))
        self.assertFalse(self.toasts._expired_without_date(self.services['Real-Debrid'], self.client({'premium': 0})))

    def test_the_toast_says_expired_again(self):
        ad = self.services['AllDebrid']
        module = types.SimpleNamespace(AllDebridAPI=self.client({'status': 'success', 'user': {'premiumUntil': 0}}))
        with mock.patch.object(self.toasts, '_get_pov_lib_path', return_value=str(ROOT)), \
                mock.patch.object(self.toasts, '_import_client', return_value=module):
            days = self.toasts._get_days_remaining(ad)
        self.assertEqual(days, 0)
        self.assertTrue(self.toasts._should_show(days, 0))
        self.assertIn('לא בתוקף', self.toasts._build_message(ad, days))


class TraktManagerMixedList(unittest.TestCase):
    def test_a_mixed_personal_list_is_read(self):
        cfg = {p['id']: p for p in runpy.run_path(str(PATCHES / 'patches_config.py'))['PATCH_CONFIG']}
        patch = cfg['pov_trakt_manager_mixed_list']
        self.assertTrue(patch['optional'])
        body = '\n'.join(line[2:] for line in patch['hook'].splitlines())
        scope = {}
        exec('def check(self, list_items):\n' + '\n'.join('\t' + line for line in body.splitlines()), scope)
        items = [{'type': 'show', 'show': {'ids': {'tmdb': 1399}}}, {'type': 'movie', 'movie': {'ids': {'tmdb': 603}}}]
        film = types.SimpleNamespace(mediatype='movie', tmdb_id=603)
        series = types.SimpleNamespace(mediatype='tvshow', tmdb_id=1399)
        self.assertTrue(scope['check'](film, items))
        self.assertTrue(scope['check'](series, items))
        self.assertFalse(scope['check'](types.SimpleNamespace(mediatype='movie', tmdb_id=1), items))


class SearchLine(unittest.TestCase):
    def test_the_combined_search_line_is_named_in_hebrew(self):
        cfg = {p['id']: p for p in runpy.run_path(str(PATCHES / 'patches_config.py'))['PATCH_CONFIG']}
        patch = cfg['pov_search_combined_hebrew']
        self.assertTrue(patch['optional'])
        self.assertIn("'Combined Movies/TV Shows (TMDb)'", patch['anchor'])
        self.assertEqual(patch['hook'].strip(), "multi_str = 'סרטים וסדרות יחד (TMDb)'")


if __name__ == '__main__':
    unittest.main()
