"""The unified package, including compatibility with older manifests."""
import ast
import io
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

import povil_place_for_tests
from test_provisioning_gate import _load_function

ROOT = Path(__file__).resolve().parents[1]
LIBS = ROOT / 'plugin.program.kodipovilwizard/resources/libs'
ORIGINAL = 'skin.povil.onyx'
SECOND = ORIGINAL + '2'
UPDATER = LIBS / 'modular_updater.py'


class OptionalOnyxTests(unittest.TestCase):
    def test_package_and_default(self):
        self.assertFalse((ROOT / SECOND / 'addon.xml').exists())
        root = ET.parse(ROOT / ORIGINAL / 'addon.xml').getroot()
        self.assertEqual(root.get('id'), ORIGINAL)
        self.assertEqual(root.get('name'), 'Onyx')
        self.assertIsNotNone(root.find("extension[@point='xbmc.gui.skin']"))
        self.assertIn("DEFAULT_SKIN = 'skin.povil.onyx'", (LIBS / 'build_skin.py').read_text('utf8'))
        self.assertEqual(ET.parse(ROOT / 'userdata/guisettings.xml').findtext(
            "setting[@id='lookandfeel.skin']"), ORIGINAL)

    def test_cinema_ships_inside_the_unified_skin(self):
        skin = ROOT / ORIGINAL
        for name in ('scripts/cinema51.py', 'scripts/memory51.py', 'scripts/journeys51.json',
                     'resources/skins/Default/1080i/OnyxCinema51.xml'):
            self.assertTrue((skin / name).is_file(), name)
        self.assertFalse(list((skin / 'scripts').rglob('*.pyc')))

    def test_preview_order(self):
        key = _load_function(UPDATER, '_version_tuple', {}, 'ModularUpdater')
        versions = ['1.0.60', '2.0.0~alpha24', '2.0.0~alpha25', '2.0.0', '2.0.1', '2.1.0', '2.2.0', '2.3.0', '2.4.0', '2.4.1']
        for left, right in zip(versions, versions[1:]):
            self.assertLess(key(None, left), key(None, right))

    def test_optional_manifest_is_separate(self):
        script = ROOT / '.github/scripts/gen_manifest.py'
        tree = ast.parse(script.read_text('utf8'))
        literal = next(node.value for node in ast.walk(tree)
                       if isinstance(node, ast.Assign) and any(
                           getattr(t, 'id', '') == 'manifest' for t in node.targets)
                       and isinstance(node.value, ast.Dict))
        tables = {k.value: v for k, v in zip(literal.keys, literal.values)}
        env = {'entries': {ORIGINAL: 1, SECOND: 2}, 'OPTIONAL_SKINS': {SECOND}}
        def section(key):
            return eval(compile(ast.Expression(tables[key]), str(script), 'eval'), env)
        self.assertEqual(section('addons'), {ORIGINAL: 1})
        self.assertEqual(section('optional_skins'), {SECOND: 2})

    def test_only_known_skins_are_exposed(self):
        entry = dict(id=SECOND, version='2.0.0', type='skin', size=100, sha256='a' * 64, zip='https://example.invalid')
        obj = types.SimpleNamespace(OPTIONAL_SKINS={SECOND}, manifest_url='https://example.invalid')
        read = _load_function(UPDATER, '_load_manifest', dict(json=json, logging=Mock(),
            CONFIG=types.SimpleNamespace(USER_AGENT='test'), xbmc=Mock()), 'ModularUpdater')
        for other, installed in [({}, False), ([], False), ({SECOND: None}, False),
                                 ({SECOND: dict(entry, id=ORIGINAL)}, False),
                                 ({SECOND: dict(entry, type='plugin')}, False),
                                 ({SECOND: entry, 'unknown': entry}, True)]:
            body = json.dumps({'addons': {ORIGINAL: {}}, 'optional_skins': other}).encode()
            with patch('urllib.request.build_opener') as opener:
                opener.return_value.open.return_value = io.BytesIO(body)
                self.assertEqual(set(read(obj)['addons']), {ORIGINAL, SECOND} if installed else {ORIGINAL})

    def test_no_install_on_decline_or_in_a_child_profile(self):
        for policy, yes, available in [(None, False, False), ({'age': 8}, True, False)]:
            gui = Mock()
            dialog = gui.Dialog.return_value
            def select(title, choices):
                label = 'סקין Onyx 2.0'
                self.assertEqual(label in choices, available)
                self.assertEqual(sum('Onyx' in name for name in choices), 1)
                return -1
            dialog.select.side_effect = select
            dialog.yesno.return_value = yes
            kodi = Mock()
            kodi.getSkinDir.return_value = 'skin.estuary'
            kodi.getCondVisibility.return_value = False
            ensure, switch = Mock(), Mock()
            guard = types.SimpleNamespace(active_policy=lambda: policy)
            mods = {'resources.libs.patches': types.SimpleNamespace(profile_age_guard=guard, povil_place=povil_place_for_tests.place()),
                    'resources.libs': types.SimpleNamespace(build_skin=Mock()),
                    'resources.libs.gui': types.SimpleNamespace(window=Mock())}
            with patch.dict(sys.modules, mods):
                picker = _load_function(LIBS / 'wizard.py', 'build_switch_skin',
                    dict(xbmcgui=gui, xbmc=kodi, CONFIG=Mock(), ensure_modular_skin=ensure,
                         switch_skin_in_gui_settings=switch))
                picker()
            dialog.select.assert_called_once()
            ensure.assert_not_called()
            switch.assert_not_called()


class MigrationTests(unittest.TestCase):
    def setUp(self):
        import importlib.util
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.active = Path(tmp.name).resolve()
        self.src = self.active / 'addon_data' / SECOND / 'settings.xml'
        self.dst = self.active / 'addon_data' / ORIGINAL / 'settings.xml'
        for path, value in ((self.src, 'true'), (self.dst, 'false')):
            path.parent.mkdir(parents=True)
            path.write_text('<settings><setting id="onyx2lowmotion">%s</setting></settings>' % value)
        self.kodi = Mock()
        self.kodi.getSkinDir.return_value = SECOND
        self.kodi.getCondVisibility.side_effect = lambda cond: cond == 'Window.IsActive(home)'
        self.build = Mock()
        self.monitor = Mock()
        self.monitor.abortRequested.return_value = False
        self.vfs = Mock()
        self.vfs.translatePath.return_value = str(self.active)
        retirement = Mock()
        retirement._wait.return_value = True
        retirement._atomic.side_effect = lambda p, d: Path(p).write_bytes(d)
        libs = types.SimpleNamespace(build_skin=self.build, skin_retirement=retirement, wizard=Mock())
        libs.wizard.ensure_onyx_installed.return_value = False
        mods = {'xbmc': self.kodi, 'xbmcgui': Mock(), 'xbmcvfs': self.vfs, 'resources.libs': libs}
        mockmods = patch.dict(sys.modules, mods)
        mockmods.start()
        self.addCleanup(mockmods.stop)
        spec = importlib.util.spec_from_file_location('preview_migration', LIBS / 'onyx_migration.py')
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)

    def move(self, addons=ROOT):
        return self.m.move(self.monitor, str(self.active), str(addons))

    def test_switch_and_backup(self):
        original = self.dst.read_bytes()
        self.build.switch.side_effect = lambda target: setattr(self.kodi.getSkinDir, 'return_value', target)
        self.assertTrue(self.move())
        self.assertEqual(self.dst.read_bytes(), self.src.read_bytes())
        self.assertEqual(self.dst.with_name('settings.xml.before-onyx2').read_bytes(), original)
        self.assertFalse(self.move())
        self.build.switch.assert_called_once_with(ORIGINAL)

    def test_switch_failure_restores_previous_settings(self):
        original = self.dst.read_bytes()
        self.src.with_name('recaps.json').write_text('{"series": []}')
        self.assertFalse(self.move())
        self.build.switch.assert_called_once()
        self.assertEqual(self.dst.read_bytes(), original)
        self.assertFalse(self.dst.with_name('recaps.json').exists())
        self.assertTrue(self.src.with_name('recaps.json').exists())

    def test_offline_different_profile_or_player_does_not_switch(self):
        original = self.dst.read_bytes()
        self.assertFalse(self.move(self.active))
        self.kodi.getCondVisibility.side_effect = lambda cond: True
        self.assertFalse(self.move())
        self.kodi.getCondVisibility.side_effect = lambda cond: cond == 'Window.IsActive(home)'
        self.vfs.translatePath.return_value = str(self.active / 'other')
        self.assertFalse(self.move())
        self.build.switch.assert_not_called()
        self.assertEqual(self.dst.read_bytes(), original)

