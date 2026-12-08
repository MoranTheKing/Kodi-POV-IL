"""Wizard 0.5.73: POV 6.12.06 (8 Dec 2026). The pin job stopped it ("patches do not fit"): its session.py only
reordered two imports (a new digest), and three required + two optional anchors moved -- run() of the TV show and
episode lists calls a local `worker` (build_tvshow_results / build_episode_results) instead of self.worker(), the
combined search also finds people, and the Trakt list manager tests the mediatype exactly. 6.12.06 also checks
POV's settings.xml before opening the settings, with a typo (text.startwith) that stops them from opening.
"""
import importlib.util
import os
import pathlib
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATCHES = ROOT / 'plugin.program.kodipovilwizard/resources/libs/patches'


def load(name):
    spec = importlib.util.spec_from_file_location('povil_%s_0606_under_test' % name, PATCHES / ('%s.py' % name))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def config():
    return {p['id']: p for p in load('patches_config').PATCH_CONFIG}


def stubs():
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
    return {'xbmc': xbmc, 'xbmcaddon': xbmcaddon, 'xbmcvfs': xbmcvfs, 'resources': types.ModuleType('resources'),
            'resources.libs': types.ModuleType('resources.libs'), 'resources.libs.common': common,
            'resources.libs.common.logging': logging}


def engine():
    with patch.dict(sys.modules, stubs()):
        spec = importlib.util.spec_from_file_location('povil_engine_6_12_06', PATCHES.parent / 'patch_engine.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module.PatchEngine([])


def apply(text, *ids):
    e, cfg = engine(), config()
    for pid in ids:
        text, _changed, status = e._apply_single_patch(text, dict(cfg[pid]), '\n')
        assert status == 'applied', (pid, status)
    return text


# POV 6.12.06, resources/lib/menus/tvshows.py (Menu.run, trimmed)
TVSHOWS_RUN = (
    'class Menu:\n'
    '\tdef build_tvshow_results(self):\n'
    '\t\treturn list(self.list)\n'
    '\n'
    '\tdef run(self):\n'
    '\t\thandle = int(kodi_utils.argv1())\n'
    '\t\ttry:\n'
    '\t\t\tworker, view_type, content_type = self.build_tvshow_results, \'view.tvshows\', \'tvshows\'\n'
    '\t\t\tkodi_utils.add_items(handle, worker())\n'
    '\t\texcept: pass\n')

# POV 6.12.06, resources/lib/menus/episodes.py (Menu.run, trimmed)
EPISODES_RUN = (
    'class Menu:\n'
    '\tdef build_episode_results(self):\n'
    '\t\treturn list(self.list)\n'
    '\n'
    '\tdef run(self):\n'
    '\t\thandle = int(kodi_utils.argv1())\n'
    '\t\tworker, view_type, content_type = self.build_episode_results, \'view.episodes_lists\', \'episodes\'\n'
    '\t\tif self.list: kodi_utils.add_items(handle, worker())\n')

# POV 6.12.06, resources/lib/modules/kodi_utils.py
OPEN_SETTINGS_6_12_06 = (
    'def open_settings(query, addon=None):\n'
    '\tif not addon: addon = validate_settings_file(get_addoninfo(\'id\'))\n'
    '\texecute_builtin(\'Addon.OpenSettings(%s)\' % (addon or \'\'))\n'
    '\tif not query: return\n'
    '\n'
    'def validate_settings_file(addon_id):\n'
    '\tfrom xml.parsers.expat import ParserCreate, ExpatError\n'
    '\tparser = ParserCreate()\n'
    '\tprofile_xml = xbmcvfs.translatePath(\'special://profile/addon_data/%s/settings.xml\' % addon_id)\n'
    '\ttry: # python open succeeds where xbmcvfs sometimes fails\n'
    '\t\twith open(profile_xml, \'r\') as xml_file: text = xml_file.read()\n'
    '\t\tassert text.startwith(\'<settings\')\n'
    '\t\tparser.Parse(text, True)\n'
    '\texcept (AssertionError, ExpatError): # kodi 19+ starts at version 2\n'
    '\t\twith open(profile_xml, \'w\') as xml_file: xml_file.write(\'<settings version="2"/>\')\n'
    '\treturn addon_id\n')

# POV 6.12.04, the same place
OPEN_SETTINGS_6_12_04 = (
    'def open_settings(query, addon=None):\n'
    '\thide_busy_dialog()\n'
    '\tif not addon: addon = get_addoninfo(\'id\')\n'
    '\texecute_builtin(\'Addon.OpenSettings(%s)\' % addon)\n')


class Anchors(unittest.TestCase):
    def test_each_moved_patch_knows_6_12_06(self):
        cfg = config()
        new = {
            'pov_widget_budget_tvshows': 'kodi_utils.add_items(handle, worker())',
            'pov_next_episode_widget_budget': 'if self.list: kodi_utils.add_items(handle, worker())',
            'pov_continuation_show_sources': '\t\t\tkodi_utils.add_items(handle, worker())',
            'pov_search_combined_hebrew': "\t\tsearch_str, people_str, multi_str = ls(32450), ls(32507), "
                                          "'Combined Movies/TV Shows/People (TMDb)'",
            'pov_trakt_manager_mixed_list': "\t\treturn self.tmdb_id in {\n\t\t\ti['movie' if self.mediatype in "
                                            "('movie', 'movies') else 'show']['ids']['tmdb']",
        }
        for pid, anchor in new.items():
            self.assertIn(anchor, [alt['anchor'] for alt in cfg[pid].get('alternatives') or []], pid)

    def test_the_budgets_wrap_the_local_worker(self):
        cfg = config()
        for pid, wrap in (('pov_widget_budget_tvshows', 'worker = pov_widget_budget.wrap_worker(self, worker)'),
                          ('pov_next_episode_widget_budget',
                           'worker = pov_widget_budget.wrap_next_episode_worker(self, worker)')):
            alt = next(a for a in cfg[pid]['alternatives'] if 'worker())' in a['anchor'] and 'self.worker' not in a['anchor'])
            self.assertTrue(alt['hook'].rstrip().endswith(wrap), pid)
            self.assertNotIn('self.worker', alt['hook'], pid)

    def test_the_trakt_manager_follows_6_12_06s_test(self):
        alt = config()['pov_trakt_manager_mixed_list']['alternatives'][0]
        self.assertIn("self.mediatype in ('movie', 'movies')", alt['hook'])

    def test_the_combined_search_says_people_too(self):
        alt = config()['pov_search_combined_hebrew']['alternatives'][0]
        self.assertIn("multi_str = 'סרטים, סדרות ואנשים (TMDb)'", alt['hook'])

    def test_the_new_session_digest_is_known(self):
        source = (PATCHES / 'pov_http_session.py').read_text(encoding='utf-8')
        self.assertIn("'a91252d491016e398ab6743b7b60252361c85fd79512849b9b32d92e1885eb20',  # 6.12.06", source)


class LocalWorker(unittest.TestCase):
    def run_menu(self, text, wrapper_name):
        calls = []
        budget = types.ModuleType('pov_widget_budget')

        def wrap(instance, original):
            calls.append(original.__name__)
            return lambda: original()[:1]
        setattr(budget, wrapper_name, wrap)
        added = []
        kodi_utils = types.SimpleNamespace(argv1=lambda: '1', add_items=lambda handle, items: added.append(items))
        scope = {'kodi_utils': kodi_utils}
        with patch.dict(sys.modules, dict(stubs(), pov_widget_budget=budget)):
            exec(compile(text, 'menu.py', 'exec'), scope)
            menu = scope['Menu']()
            menu.list = ['a', 'b', 'c']
            menu.params = {}
            menu.run()
        return calls, added

    def test_tv_shows(self):
        text = apply(TVSHOWS_RUN, 'pov_widget_budget_tvshows')
        self.assertLess(text.index('worker = pov_widget_budget.wrap_worker(self, worker)'),
                        text.index('kodi_utils.add_items(handle, worker())'))
        calls, added = self.run_menu(text, 'wrap_worker')
        self.assertEqual((calls, added), (['build_tvshow_results'], [['a']]))

    def test_next_episodes(self):
        text = apply(EPISODES_RUN, 'pov_next_episode_widget_budget')
        calls, added = self.run_menu(text, 'wrap_next_episode_worker')
        self.assertEqual((calls, added), (['build_episode_results'], [['a']]))

    def test_the_show_exclusions_land_on_the_same_line(self):
        text = apply(TVSHOWS_RUN, 'pov_widget_budget_tvshows', 'pov_continuation_show_sources')
        self.assertLess(text.index('pov_continue_watching.filter_show_sources(self)'),
                        text.index('kodi_utils.add_items(handle, worker())'))
        compile(text, 'tvshows.py', 'exec')


class SettingsFileCheck(unittest.TestCase):
    def run_open(self, text, path):
        opened, hidden = [], []
        scope = {'get_addoninfo': lambda key: 'plugin.video.pov', 'execute_builtin': opened.append,
                 'hide_busy_dialog': lambda: hidden.append(True),
                 'xbmcvfs': types.SimpleNamespace(translatePath=lambda value: path)}
        exec(compile(text, 'kodi_utils.py', 'exec'), scope)
        scope['open_settings'](None)
        return opened, hidden

    def test_6_12_06_cannot_open_its_settings(self):
        with tempfile.TemporaryDirectory() as raw:
            path = os.path.join(raw, 'settings.xml')
            with open(path, 'w', encoding='utf-8') as f:
                f.write('<settings version="2"><setting id="trakt.user">x</setting></settings>')
            with self.assertRaises(AttributeError):        # str has no startwith
                self.run_open(OPEN_SETTINGS_6_12_06, path)
            with self.assertRaises(FileNotFoundError):     # no settings.xml yet
                self.run_open(OPEN_SETTINGS_6_12_06, os.path.join(raw, 'none.xml'))

    def test_the_settings_open_and_the_file_is_left_alone(self):
        text = apply(OPEN_SETTINGS_6_12_06, 'pov_settings_file_check_off')
        with tempfile.TemporaryDirectory() as raw:
            path = os.path.join(raw, 'settings.xml')
            body = '<?xml version="1.0" ?>\n<settings version="2"><setting id="trakt.user">x</setting></settings>'
            with open(path, 'w', encoding='utf-8') as f:
                f.write(body)
            opened, hidden = self.run_open(text, path)
            self.assertEqual(opened, ['Addon.OpenSettings(plugin.video.pov)'])
            self.assertEqual(hidden, [True])
            with open(path, encoding='utf-8') as f:
                self.assertEqual(f.read(), body, 'a fixed upstream check would have overwritten it')
            self.assertEqual(self.run_open(text, os.path.join(raw, 'none.xml'))[0],
                             ['Addon.OpenSettings(plugin.video.pov)'])

    def test_an_older_pov_has_nothing_to_patch(self):
        e = engine()
        _text, changed, status = e._apply_single_patch(OPEN_SETTINGS_6_12_04,
                                                       dict(config()['pov_settings_file_check_off']), '\n')
        self.assertEqual((changed, status), (False, 'superseded'))


if __name__ == '__main__':
    unittest.main()
