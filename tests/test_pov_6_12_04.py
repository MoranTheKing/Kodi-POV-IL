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


# Wizard 0.5.68: get_last_episodes (already in 6.12.03) sits above get_next_episodes, both opening with the same two lines.
WATCHED_CACHE_6_12_04 = (
    'def get_last_episodes(watched_indicators, days=7):\n'
    '\tcutoff = 1\n'
    '\tcommand = """\n\t\tSELECT media_id, title, last_played, season, episode\n\t\tFROM (\n'
    '\t\t\tSELECT *, ROW_NUMBER() OVER (\n\t\t\t\tPARTITION BY media_id ORDER BY last_played DESC\n'
    '\t\t\t) AS r\n\t\t) AS t\n\t"""\n'
    '\treturn [cutoff]\n'
    '\n'
    'def get_next_episodes(watched_indicators):\n'
    '\tcommand = """\n\t\tSELECT media_id, title, last_played, season, episode\n\t\tFROM (\n'
    '\t\t\tSELECT *, ROW_NUMBER() OVER (\n\t\t\t\tPARTITION BY media_id ORDER BY season DESC, episode DESC\n'
    '\t\t\t) AS r\n\t\t) AS t\n\t"""\n'
    '\treturn []\n')


def engine():
    import types
    from unittest.mock import patch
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
    modules = {'xbmc': xbmc, 'xbmcaddon': xbmcaddon, 'xbmcvfs': xbmcvfs, 'resources': types.ModuleType('resources'),
               'resources.libs': types.ModuleType('resources.libs'), 'resources.libs.common': common,
               'resources.libs.common.logging': logging}
    with patch.dict(sys.modules, modules):
        spec = importlib.util.spec_from_file_location('povil_engine_6_12_04', PATCHES.parent / 'patch_engine.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module.PatchEngine([])


def function_of(text, marker):
    at = text.index(marker)
    start = text.rfind('\ndef ', 0, at) + 1
    return text[start + 4:text.index('(', start)]


class NextHistoryPlace(unittest.TestCase):
    def setUp(self):
        self.patch = dict(next(p for p in load('patches_config').PATCH_CONFIG if p['id'] == 'pov_indexed_next_history'),
                          enabled=True)
        self.old = dict(self.patch, marker='# WIZARD_POV_INDEXED_NEXT_HISTORY_v1',
                        anchor='\tcommand = """\n\t\tSELECT media_id, title, last_played, season, episode')

    def test_the_anchor_names_get_next_episodes_only(self):
        self.assertEqual(WATCHED_CACHE_6_12_04.count(self.patch['anchor']), 1)
        self.assertEqual(self.patch['marker'], '# WIZARD_POV_INDEXED_NEXT_HISTORY_v2')

    def test_an_installed_v1_moves_out_of_get_last_episodes(self):
        e = engine()
        v1, _, status = e._apply_single_patch(WATCHED_CACHE_6_12_04, self.old, '\n')
        self.assertEqual((status, function_of(v1, self.old['marker'])), ('applied', 'get_last_episodes'))
        v2, _, status = e._apply_single_patch(v1, self.patch, '\n')
        self.assertEqual((status, function_of(v2, self.patch['marker'])), ('upgraded', 'get_next_episodes'))
        self.assertEqual(v2.count('BEGIN PATCH ID: pov_indexed_next_history'), 1)
        self.assertNotIn(self.old['marker'], v2)
        self.assertEqual(e._apply_single_patch(v2, self.patch, '\n')[2], 'skipped_current')
        compile(v2, 'watched_cache.py', 'exec')


class RepeatedAnchorAudit(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('povil_verify_under_test',
                                                      ROOT / '.github/scripts/verify_pov_patches.py')
        self.verify = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.verify)

    def test_a_repeated_anchor_stops_the_pin(self):
        import tempfile
        with tempfile.TemporaryDirectory() as raw:
            host = pathlib.Path(raw)
            (host / 'resources/lib/caches').mkdir(parents=True)
            (host / 'resources/lib/caches/watched_cache.py').write_text(WATCHED_CACHE_6_12_04, encoding='utf-8')
            entry = dict(id='next', target_file='resources/lib/caches/watched_cache.py', enabled=True,
                         anchor='\tcommand = """\n\t\tSELECT media_id, title, last_played, season, episode')
            self.assertEqual(self.verify.audit_unique_anchors(host, [entry]),
                             ['next: its anchor is in resources/lib/caches/watched_cache.py 2 times'])
            self.assertEqual(self.verify.audit_unique_anchors(host, [dict(entry, anchor_repeats='first')]), [])
            self.assertEqual(self.verify.audit_unique_anchors(host, [dict(entry, enabled=False)]), [])
            real = next(p for p in load('patches_config').PATCH_CONFIG if p['id'] == 'pov_indexed_next_history')
            self.assertEqual(self.verify.audit_unique_anchors(host, [real]), [])

    def test_the_verifier_runs_the_audit_before_the_hooks(self):
        source = (ROOT / '.github/scripts/verify_pov_patches.py').read_text(encoding='utf-8')
        self.assertLess(source.index('problems = audit_unique_anchors(host, config)'), source.index('first = Engine(config).run()'))


if __name__ == '__main__':
    unittest.main()
