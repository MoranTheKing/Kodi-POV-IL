"""Wizard 0.5.66: POV 6.12.04 (5 Dec 2026). Its list builders call `handle`, not `__handle__`, and its mark routes are
mark_movie / mark_episode / mark_season / mark_tvshow. A viewer's fresh install stopped on five missing anchors
("Fresh source patches are incomplete"); tools/auto_bump_pov_pin.py on the official zip: 140 applied, 0 missing.
"""
import importlib.util
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATCHES = ROOT / 'plugin.program.kodipovilwizard/resources/libs/patches'


def load(name):
    spec = importlib.util.spec_from_file_location('povil_%s_under_test' % name, PATCHES / ('%s.py' % name))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Anchors(unittest.TestCase):
    def test_each_patch_knows_both_povs(self):
        config = {p['id']: p for p in load('patches_config').PATCH_CONFIG}
        both = {
            'pov_widget_budget_movies': ('kodi_utils.add_items(__handle__, worker())', 'kodi_utils.add_items(handle, worker())'),
            'pov_widget_budget_tvshows': ('kodi_utils.add_items(__handle__, self.worker())', 'kodi_utils.add_items(handle, self.worker())'),
            'pov_next_episode_widget_budget': ('if self.list: kodi_utils.add_items(__handle__, self.worker())',
                                               'if self.list: kodi_utils.add_items(handle, self.worker())'),
            'pov_continuation_show_sources': ('\t\t\tkodi_utils.add_items(__handle__, self.worker())',
                                              '\t\t\tkodi_utils.add_items(handle, self.worker())'),
            'pov_continuation_season_picker': ('def mark_as_watched_unwatched_season(params):', 'def mark_season(params):'),
        }
        for pid, (old, new) in both.items():
            patch = config[pid]
            self.assertEqual(patch['anchor'], old, pid)
            self.assertIn(new, [alt['anchor'] for alt in patch.get('alternatives') or []], pid)


class Routes(unittest.TestCase):
    def test_a_mark_is_known_by_either_name(self):
        snap = load('pov_list_snapshot')
        for mode, kind in (('mark_as_watched_unwatched_movie', 'movie'), ('mark_movie', 'movie'),
                           ('mark_as_watched_unwatched_episode', 'episode'), ('mark_episode', 'episode')):
            self.assertEqual(snap.MARK_MODES[mode], kind)
            self.assertTrue(snap._marks_route('plugin://plugin.video.pov/?mode=%s&action=mark_as_watched&tmdb_id=1' % mode, kind))
        self.assertFalse(snap._marks_route('plugin://plugin.video.pov/?mode=mark_season&action=mark_as_watched', 'episode'))

    def test_the_season_picker_asks_for_the_povs_own_route(self):
        cw = load('pov_continue_watching')
        sys.modules.pop('caches', None)
        self.assertEqual(cw.season_mode(), 'mark_as_watched_unwatched_season', 'no POV here: the older name')
        calls = []
        native = {'mark_season': lambda p: calls.append(('new', p['season']))}
        source = (PATCHES / 'pov_continue_watching.py').read_text(encoding='utf-8')
        self.assertIn("native.get('mark_season') or native.get('mark_as_watched_unwatched_season')", source)
        self.assertNotIn("native['mark_as_watched_unwatched_season']", source, 'the host-names audit would refuse 6.12.04')
        self.assertTrue(callable(native['mark_season']))


if __name__ == '__main__':
    unittest.main()
