"""Regressions for native profile setup and build navigation after skin changes."""
import ast
import importlib.util
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET
import kodi_command_for_tests
from test_provisioning_gate import _load_function, ROOT
from test_build_profiles import store, ARCHIVE

LIBS = ROOT / 'plugin.program.kodipovilwizard/resources/libs'
# what build_skin.py calls by name
NAMES = {}
for _node in ast.parse((LIBS / 'build_skin.py').read_text('utf-8')).body:
    if isinstance(_node, ast.Assign):
        exec(compile(ast.Module([_node], []), 'build_skin.py', 'exec'), NAMES)


class SkinProfileCompletionTests(unittest.TestCase):
    def test_arctic_resource_capability_is_not_enabled_as_an_addon(self):
        with tempfile.TemporaryDirectory() as raw:
            addons = Path(raw)
            for ident, dependency in (('skin.arctic.fuse.3', 'resource.font.robotocjksc'),
                                       ('resource.font.robotocjksc', 'kodi.resource')):
                folder = addons / ident; folder.mkdir()
                (folder / 'addon.xml').write_text(
                    '<addon><requires><import addon="' + dependency + '" /></requires></addon>')
            enabled = set(); calls = []
            def rpc(method, params):
                ident = params['addonid']; calls.append(ident)
                self.assertNotEqual(ident, 'kodi.resource')
                if method == 'Addons.SetAddonEnabled':
                    enabled.add(ident); return 'OK'
                return {'addon': {'enabled': ident in enabled}}
            scope = dict(os=__import__('os'), ET=ET, rpc=rpc,
                         xbmcvfs=types.SimpleNamespace(translatePath=lambda path:
                             str(addons / path.split('special://home/addons/')[-1])))
            fn = _load_function(LIBS / 'build_skin.py', 'enable_skin', scope)
            fn.__globals__['enable_skin'] = fn
            self.assertTrue(fn('skin.arctic.fuse.3'))
            self.assertEqual(enabled, {'skin.arctic.fuse.3', 'resource.font.robotocjksc'})

    def test_estuary_sidebar_initialized_per_profile_once(self):
        flags = set(); calls = []
        def builtin(command):
            calls.append(command)
            if command.startswith('Skin.SetBool('):
                flags.add(command[13:-1])
            elif command.startswith('Skin.Reset('):
                flags.discard(command[11:-1])
        fn = _load_function(LIBS / 'build_skin.py', 'prepare_active_skin_defaults', dict(NAMES,
            kodi_command=types.SimpleNamespace(finish=builtin),
            xbmc=types.SimpleNamespace(getSkinDir=lambda: 'skin.estuary',
                getCondVisibility=lambda condition: condition[16:-1] in flags)))
        with patch.dict('sys.modules', {'resources.libs': types.SimpleNamespace(
                child_profiles=types.SimpleNamespace(sync_active=lambda:False))}):
            self.assertTrue(fn())
        self.assertIn('HomeMenuNoMusicButton', flags)
        self.assertIn('HomeMenuNoPicturesButton', flags)
        self.assertIn('HomeMenuNoMovieButton', flags)
        self.assertIn('HomeMenuNoTVShowButton', flags)
        count = len(calls)
        flags.remove('HomeMenuNoMusicButton')  # user later re-enables Music
        with patch.dict('sys.modules', {'resources.libs': types.SimpleNamespace(
                child_profiles=types.SimpleNamespace(sync_active=lambda:False))}):
            self.assertFalse(fn())
        self.assertEqual(len(calls), count)
        self.assertNotIn('HomeMenuNoMusicButton', flags)

    def test_regular_and_child_use_same_picker_but_incomplete_policy_cannot(self):
        dialog = unittest.mock.Mock(); picker = unittest.mock.Mock()
        policy = [None]
        fn = _load_function(LIBS / 'build_profiles.py', 'choose_skin', dict(
            profile_age_guard=types.SimpleNamespace(active_policy=lambda: policy[0]),
            xbmc=types.SimpleNamespace(getCondVisibility=lambda _: False),
            xbmcgui=types.SimpleNamespace(Dialog=lambda: dialog), _wait_dialogs=lambda: True))
        with patch.dict('sys.modules', {'resources.libs': types.SimpleNamespace(
                wizard=types.SimpleNamespace(build_switch_skin=picker))}):
            fn(); picker.assert_called_once()
            policy[0] = {'age': 7}; fn()
            self.assertEqual(picker.call_count, 2)
            policy[0] = {'blocked': True}; fn()
            self.assertEqual(picker.call_count, 2); dialog.ok.assert_called_once()

    def test_live_settings_save_uses_native_path_and_verifies_profile_skin(self):
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / 'guisettings.xml'
            path.write_text('<settings><setting id="lookandfeel.skin">skin.estuary</setting></settings>')
            calls, later = [], []
            def wait(seconds):
                if later:
                    path.write_text(later.pop(0))
                return False
            fn = _load_function(LIBS / 'build_skin.py', 'persist_live_settings',
                dict(ET=ET, xbmcvfs=types.SimpleNamespace(translatePath=lambda _: str(path)),
                     xbmc=types.SimpleNamespace(getSkinDir=lambda: 'skin.estuary', Monitor=lambda: types.SimpleNamespace(waitForAbort=wait)),
                     kodi_command=types.SimpleNamespace(finish=calls.append)))
            whole = path.read_text()
            self.assertTrue(fn())
            self.assertEqual(calls, ['Skin.Reset(POVIL.NothingToReset)'])
            path.write_text('<settings><setting id="lookandfeel.skin">skin.povil.onyx</setting></settings>')
            self.assertFalse(fn())
            later[:] = ['<settings><setting id="look', whole]      # a slow disk: Kodi is still writing it
            self.assertTrue(fn())

    def test_estuary_build_pages_never_open_the_empty_native_library(self):
        root = ET.parse(ROOT / 'skin.estuary/xml/Home.xml').getroot()
        items = root.findall('.//control[@id="9000"]/content/item')
        self.assertEqual(items[0].findtext('label'), 'מסך הבית')
        self.assertEqual(items[0].findtext('onclick'), 'SetFocus(14100)')
        self.assertEqual(sum(v.findtext("property[@name='id']")=='favorites' for v in items), 1)
        self.assertFalse(any(n.findtext("param[@name='list_id']") in ('5910','5911','6910','6911')
                             for n in root.findall('.//include')))
        for kind, action in (('movies', 'MovieList'), ('tvshows', 'TVShowList')):
            item = next(v for v in items if v.findtext("property[@name='id']") == kind)
            self.assertIn('plugin.video.pov', item.findtext('onclick'))
            self.assertIn(action, item.findtext('onclick'))
        power = (ROOT / 'skin.estuary/xml/DialogButtonMenu.xml').read_text('utf8')
        for route in ('mode=profiles', 'action=build_switch_skin', 'mode=myservices'):
            self.assertIn(route, power)

    def test_existing_estuary_v1_only_corrects_movie_and_tv_flags_once(self):
        flags={'POVIL.BuildSidebarReady'}; calls=[]
        def builtin(command):
            calls.append(command)
            if command.startswith('Skin.SetBool('): flags.add(command[13:-1])
        fn=_load_function(LIBS/'build_skin.py', 'prepare_active_skin_defaults', dict(NAMES,
            kodi_command=types.SimpleNamespace(finish=builtin),
            xbmc=types.SimpleNamespace(getSkinDir=lambda:'skin.estuary',
                getCondVisibility=lambda condition:condition[16:-1] in flags)))
        with patch.dict('sys.modules', {'resources.libs':types.SimpleNamespace(
                child_profiles=types.SimpleNamespace(sync_active=lambda:False))}):
            self.assertTrue(fn())
            self.assertFalse(any('HomeMenuNoMusicButton' in c or 'Skin.Reset' in c for c in calls))
            flags.discard('HomeMenuNoMovieButton'); count=len(calls)
            self.assertFalse(fn()); self.assertEqual(len(calls),count)
            self.assertNotIn('HomeMenuNoMovieButton', flags)

    def test_layout_defaults_restore_missing_helper_db_without_overwriting_custom_skin(self):
        with tempfile.TemporaryDirectory() as raw:
            profile = Path(raw)
            custom = profile / 'addon_data/skin.fentastic/settings.xml'
            custom.parent.mkdir(parents=True)
            custom.write_text('<settings><setting id="custom">KEEP</setting></settings>')
            calls = []
            login_hooks = []
            libs = types.SimpleNamespace(profile_store=store,
                build_profiles=types.SimpleNamespace(install_login_hooks=lambda: login_hooks.append(True)),
                fentastic_widgets=types.SimpleNamespace(repair=lambda **kwargs: calls.append(kwargs)))
            def translate(path):
                return str(ARCHIVE if 'bootstrap' in path else profile)
            import hashlib, zipfile
            fn = _load_function(LIBS / 'build_skin.py', 'prepare_layout',
                dict(NAMES, hashlib=hashlib, zipfile=zipfile, prepare_active_skin_defaults=lambda: False,
                    xbmcvfs=types.SimpleNamespace(translatePath=translate),
                    xbmc=types.SimpleNamespace(getSkinDir=lambda: 'skin.fentastic')))
            with patch.dict('sys.modules', {'resources.libs': libs}):
                self.assertTrue(fn())
                self.assertTrue(fn())
            self.assertIn('KEEP', custom.read_text())
            self.assertTrue((profile / 'addon_data/script.fentastic.helper/cpath_cache.db').exists())
            self.assertFalse((profile / 'Database').exists())
            self.assertEqual(calls, [{'reload_skin': False}] * 2)
            self.assertEqual(login_hooks, [True, True])

    def test_bootstrap_does_not_reenable_established_users_disabled_wizard(self):
        with tempfile.TemporaryDirectory() as raw:
            master = Path(raw); active = master / 'profiles/Guest'; active.mkdir(parents=True)
            (master / 'kodipovil.provisioned').write_text('1')
            (active / 'kodipovil.profile_home_ready').write_text('1')
            def translate(path):
                return str(master if 'masterprofile' in path else active)
            fn = _load_function(ROOT / 'plugin.program.kodipovilwizard/profile_bootstrap.py', 'resume',
                dict(os=__import__('os'), xbmcvfs=types.SimpleNamespace(translatePath=translate), after_a_cut=lambda: None,
                     _settled_adult=lambda *_args: False,
                     xbmcgui=types.SimpleNamespace(Window=lambda _: types.SimpleNamespace(getProperty=lambda _: ''),
                         getCurrentWindowDialogId=lambda: 9999),
                     xbmc=types.SimpleNamespace(executeJSONRPC=lambda _q: self.fail('Must not modify established choices'))))
            with patch.dict('sys.modules', {'resources.libs': types.SimpleNamespace(
                    child_profiles=types.SimpleNamespace(focus_home=lambda:None),
                    build_skin=types.SimpleNamespace(prepare_active_skin_defaults=lambda: False)),
                    'resources.libs.common': types.SimpleNamespace(safe_labels=None)}):
                self.assertFalse(fn())


if __name__ == '__main__':
    unittest.main()
