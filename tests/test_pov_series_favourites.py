"""Wizard 0.5.53: POV's favourites line on a season, and on an episode of a season's list.

A viewer, Nov 2026: "in POV's search, when you find a series you cannot add it to POV's favourites". He had opened
the series and long-pressed a season: that menu had options, extras and the watched mark, no favourites line (POV
shows "ניהול מועדפים" on the series' poster only). POV's favourites are per series, so the season and the episodes
of a season's list now carry the series' own line -- POV's favorites_choice for the whole series.
"""
import importlib.util
import runpy
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
WIZARD = ROOT / 'plugin.program.kodipovilwizard'
PATCHES = WIZARD / 'resources/libs/patches'
ENGINE = WIZARD / 'resources/libs/patch_engine.py'
CONFIG = runpy.run_path(str(PATCHES / 'patches_config.py'))['PATCH_CONFIG']
IDS = ('pov_series_favourites_season', 'pov_series_favourites_episode')
ENTRIES = [next(e for e in CONFIG if e['id'] == i) for i in IDS]
LABELS = runpy.run_path(str(PATCHES / 'pov_ui_labels.py'))
FAVOURITES = '[B]ניהול מועדפים[/B]'

# The two menus POV 6.11.04 builds in menus/seasons.py (Seasons / Episodes .build_season_list), their lines as they
# are -- as two functions, so a test can build one menu.
HOST = (
    "def season_menu(self, show, playcount, watched, season_number):\n"
    "\tfor item in [1]:\n"
    "\t\ttry:\n"
    "\t\t\tcm = []\n"
    "\t\t\tcm_append = cm.append\n"
    "\t\t\tcm_append((options_str, run_plugin % options_params))\n"
    "\t\t\tcm_append((extras_str, run_plugin % extras_params))\n"
    "\t\t\tif not playcount: cm_append((watched_str % self.watched_title, run_plugin % build_url({\n"
    "\t\t\t\t'mode': 'mark_as_watched_unwatched_season', 'action': 'mark_as_watched', 'year': show.year,\n"
    "\t\t\t\t'tmdb_id': show.tmdb_id, 'tvdb_id': show.tvdb_id, 'season': season_number, 'title': show.title\n"
    "\t\t\t})))\n"
    "\t\t\tif watched: cm_append((unwatched_str % self.watched_title, run_plugin % build_url({\n"
    "\t\t\t\t'mode': 'mark_as_watched_unwatched_season', 'action': 'mark_as_unwatched', 'year': show.year,\n"
    "\t\t\t\t'tmdb_id': show.tmdb_id, 'tvdb_id': show.tvdb_id, 'season': season_number, 'title': show.title\n"
    "\t\t\t})))\n"
    "\t\t\treturn cm\n"
    "\t\texcept: pass\n"
    "\n"
    "def episode_menu(self, show, playcount, unaired, season, episode):\n"
    "\tfor item in [1]:\n"
    "\t\ttry:\n"
    "\t\t\tcm = []\n"
    "\t\t\tcm_append = cm.append\n"
    "\t\t\tcm_append((options_str, run_plugin % options_params))\n"
    "\t\t\tcm_append((extras_str, run_plugin % extras_params))\n"
    "\t\t\tclearprog_params, unwatched_params, watched_params = '', '', ''\n"
    "\t\t\tif not unaired:\n"
    "\t\t\t\tif playcount: cm_append((unwatched_str % self.watched_title, run_plugin % build_url({\n"
    "\t\t\t\t\t'mode': 'mark_as_watched_unwatched_episode', 'action': 'mark_as_unwatched', 'year': show.year,\n"
    "\t\t\t\t\t'tmdb_id': show.tmdb_id, 'tvdb_id': show.tvdb_id, 'season': season, 'episode': episode, 'title': show.title\n"
    "\t\t\t\t})))\n"
    "\t\t\t\telse: cm_append((watched_str % self.watched_title, run_plugin % build_url({\n"
    "\t\t\t\t\t'mode': 'mark_as_watched_unwatched_episode', 'action': 'mark_as_watched', 'year': show.year,\n"
    "\t\t\t\t\t'tmdb_id': show.tmdb_id, 'tvdb_id': show.tvdb_id, 'season': season, 'episode': episode, 'title': show.title\n"
    "\t\t\t\t})))\n"
    "\t\t\treturn cm\n"
    "\t\texcept: pass\n")


def build_url(params):
    return 'plugin://plugin.video.pov/?' + '&'.join('%s=%s' % kv for kv in params.items())


def show(tmdb_id=1396, title='שובר שורות'):
    return types.SimpleNamespace(tmdb_id=tmdb_id, tvdb_id=81189, title=title, year=2008)


def patched():
    """The host run through the Wizard's patch engine, twice: (first result, second result, the patched text)."""
    xbmc = types.SimpleNamespace(LOGDEBUG=0, LOGINFO=1, LOGWARNING=2, LOGERROR=3)
    logger = types.SimpleNamespace(log=Mock())
    with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules, {
            'xbmc': xbmc, 'xbmcaddon': types.SimpleNamespace(), 'xbmcvfs': types.SimpleNamespace(),
            'resources.libs.common': types.SimpleNamespace(logging=logger)}):
        spec = importlib.util.spec_from_file_location('series_fav_engine', ENGINE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        root = Path(tmp)
        target = root / ENTRIES[0]['target_file']
        target.parent.mkdir(parents=True)
        target.write_text(HOST, encoding='utf-8')

        class Engine(module.PatchEngine):
            @staticmethod
            def _resolve_paths(_aid, filename):
                return str(root), str(root / filename)

            def _is_patch_enabled(self, entry):
                return True
        first = Engine([dict(e) for e in ENTRIES]).run()
        second = Engine([dict(e) for e in ENTRIES]).run()
        return first, second, target.read_text(encoding='utf-8')


class Pov:
    """POV's side of the menus: its settings, its strings, and the names its seasons.py has in scope."""
    def __init__(self, favourites='5', patches_dir=PATCHES):
        self.reads = []
        self.favourites = favourites
        self.patches_dir = patches_dir

        def context_menu_sort():
            self.reads.append('context')
            return {'options': 1, 'extras': 2, 'favorites': int(self.favourites), 'mark': 6}
        self.modules = types.ModuleType('modules')
        self.modules.settings = types.SimpleNamespace(context_menu_sort=context_menu_sort)
        self.modules.kodi_utils = types.SimpleNamespace(local_string=LABELS['hebrew_label'])
        self.scope = {
            'build_url': build_url, 'run_plugin': 'RunPlugin(%s)',
            'options_str': '[B]אפשרויות...[/B]', 'extras_str': '[B]תוספות...[/B]',
            'watched_str': '[B]סימון כנצפה ב-%s[/B]', 'unwatched_str': '[B]סימון כלא נצפה ב-%s[/B]',
            'options_params': 'plugin://plugin.video.pov/?mode=options_menu_choice',
            'extras_params': 'plugin://plugin.video.pov/?mode=extras_menu_choice'}

    def run(self, text, name, *args):
        xbmcvfs = types.SimpleNamespace(translatePath=lambda _p: str(self.patches_dir))
        saved_path = list(sys.path)
        with patch.dict(sys.modules, {'modules': self.modules, 'modules.settings': self.modules.settings,
                                      'modules.kodi_utils': self.modules.kodi_utils, 'xbmcvfs': xbmcvfs}):
            sys.modules.pop('pov_series_favourites', None)
            # only the hook's own line may put the Wizard's patches on the path (other tests leave them there)
            sys.path[:] = [p for p in sys.path if not p or Path(p).resolve() != PATCHES.resolve()]
            try:
                exec(compile(text, 'seasons.py', 'exec'), self.scope)
                return self.scope[name](*args)
            finally:
                sys.modules.pop('pov_series_favourites', None)
                sys.path[:] = saved_path


def menu_object():
    return types.SimpleNamespace(watched_title='POV')


def modes(menu):
    return [action.split('mode=')[1].split('&')[0].rstrip(')') for _label, action in menu]


class TheLineIsInTheConfig(unittest.TestCase):
    def test_both_menus_of_the_seasons_file_optional(self):
        for entry in ENTRIES:
            self.assertEqual((entry['addon_id'], entry['target_file']),
                             ('plugin.video.pov', 'resources/lib/menus/seasons.py'))
            self.assertTrue(entry['enabled'])
            self.assertTrue(entry['optional'])              # a POV that moved the line keeps its menu
            self.assertEqual(entry['action'], 'prepend_before')
        self.assertNotEqual(ENTRIES[0]['marker'], ENTRIES[1]['marker'])

    def test_each_anchor_is_one_line_found_once_in_pov(self):
        for entry in ENTRIES:
            self.assertNotIn('\n', entry['anchor'])
            self.assertEqual(HOST.count(entry['anchor']), 1, entry['id'])

    def test_patched_once(self):
        first, second, text = patched()
        self.assertEqual((first['applied'], first['anchor_missing']), (2, 0))
        self.assertEqual((second['applied'], second['skipped_current']), (0, 2))
        for entry in ENTRIES:
            self.assertEqual(text.count(entry['marker']), 1)
        compile(text, 'seasons.py', 'exec')


class ASeasonCarriesTheSeriesLine(unittest.TestCase):
    def setUp(self):
        self.text = patched()[2]

    def test_a_season_not_watched(self):
        menu = Pov().run(self.text, 'season_menu', menu_object(), show(), 0, 0, 2)
        self.assertEqual(modes(menu), ['options_menu_choice', 'extras_menu_choice', 'favorites_choice',
                                       'mark_as_watched_unwatched_season'])
        label, action = menu[2]
        self.assertEqual(label, FAVOURITES)
        self.assertEqual(action, 'RunPlugin(plugin://plugin.video.pov/?mode=favorites_choice&mediatype=tvshow'
                                 '&tmdb_id=1396&title=שובר שורות)')

    def test_a_season_partly_watched_keeps_both_marks_after_it(self):
        menu = Pov().run(self.text, 'season_menu', menu_object(), show(), 0, 3, 2)
        self.assertEqual(modes(menu), ['options_menu_choice', 'extras_menu_choice', 'favorites_choice',
                                       'mark_as_watched_unwatched_season', 'mark_as_watched_unwatched_season'])

    def test_it_is_the_series_that_is_added_not_the_season(self):
        action = Pov().run(self.text, 'season_menu', menu_object(), show(), 0, 0, 7)[2][1]
        self.assertIn('mediatype=tvshow', action)
        self.assertNotIn('season', action)

    def test_an_episode_of_the_season(self):
        menu = Pov().run(self.text, 'episode_menu', menu_object(), show(), 0, False, 1, 4)
        self.assertEqual(modes(menu), ['options_menu_choice', 'extras_menu_choice', 'favorites_choice',
                                       'mark_as_watched_unwatched_episode'])
        self.assertEqual(menu[2][0], FAVOURITES)
        self.assertNotIn('episode', menu[2][1])

    def test_an_episode_not_out_yet_has_it_too(self):
        menu = Pov().run(self.text, 'episode_menu', menu_object(), show(), 0, True, 1, 9)
        self.assertEqual(modes(menu), ['options_menu_choice', 'extras_menu_choice', 'favorites_choice'])


class PovsSettingAndPovsData(unittest.TestCase):
    def setUp(self):
        self.text = patched()[2]

    def test_hidden_where_pov_hides_it_on_the_series(self):
        pov = Pov(favourites='0')                           # context.favorites = 0: POV drops the line
        menu = pov.run(self.text, 'season_menu', menu_object(), show(), 0, 0, 1)
        self.assertEqual(modes(menu), ['options_menu_choice', 'extras_menu_choice', 'mark_as_watched_unwatched_season'])

    def test_the_setting_is_read_once_per_list(self):
        pov, same_list = Pov(), menu_object()
        for season in range(1, 9):
            pov.run(self.text, 'season_menu', same_list, show(), 0, 0, season)
        self.assertEqual(pov.reads, ['context'])
        pov.run(self.text, 'season_menu', menu_object(), show(), 0, 0, 1)      # another list reads it again
        self.assertEqual(pov.reads, ['context', 'context'])

    def test_a_series_pov_knows_nothing_of_gets_no_line(self):
        for unknown in (show(tmdb_id=None), show(title=None), show(title='')):
            menu = Pov().run(self.text, 'season_menu', menu_object(), unknown, 0, 0, 1)
            self.assertNotIn('favorites_choice', modes(menu))

    def test_a_setting_that_is_not_a_number_shows_the_line(self):
        pov = Pov()
        pov.modules.settings.context_menu_sort = Mock(side_effect=ValueError("invalid literal for int(): ''"))
        menu = pov.run(self.text, 'season_menu', menu_object(), show(), 0, 0, 1)
        self.assertIn('favorites_choice', modes(menu))


class PovsMenuSurvivesTheWizard(unittest.TestCase):
    def test_without_the_wizards_file_the_menu_is_povs(self):
        text = patched()[2]
        with tempfile.TemporaryDirectory() as empty:
            menu = Pov(patches_dir=Path(empty)).run(text, 'season_menu', menu_object(), show(), 0, 0, 1)
        self.assertEqual(modes(menu), ['options_menu_choice', 'extras_menu_choice', 'mark_as_watched_unwatched_season'])

    def test_a_failing_setting_read_leaves_the_menu(self):
        text = patched()[2]
        pov = Pov()
        pov.modules.settings.context_menu_sort = Mock(side_effect=RuntimeError('settings'))
        menu = pov.run(text, 'episode_menu', menu_object(), show(), 1, False, 1, 4)
        self.assertEqual(modes(menu), ['options_menu_choice', 'extras_menu_choice', 'mark_as_watched_unwatched_episode'])


if __name__ == '__main__':
    unittest.main()
