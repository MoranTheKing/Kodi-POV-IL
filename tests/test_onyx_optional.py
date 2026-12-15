"""The sibling stays optional even for pre-0.5.86 fresh installers."""
import ast
import io
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

from test_provisioning_gate import _load_function

ROOT = Path(__file__).resolve().parents[1]
LIBS = ROOT / 'plugin.program.kodipovilwizard/resources/libs'
ORIGINAL = 'skin.povil.onyx'
SECOND = ORIGINAL + '2'
UPDATER = LIBS / 'modular_updater.py'


class OptionalOnyxTests(unittest.TestCase):
    def test_package_and_default(self):
        root = ET.parse(ROOT / SECOND / 'addon.xml').getroot()
        self.assertEqual(root.get('id'), SECOND)
        self.assertEqual(root.get('name'), 'Onyx 2.0')
        self.assertIsNotNone(root.find("extension[@point='xbmc.gui.skin']"))
        self.assertIn("DEFAULT_SKIN = 'skin.povil.onyx'", (LIBS / 'build_skin.py').read_text('utf8'))
        self.assertEqual(ET.parse(ROOT / 'userdata/guisettings.xml').findtext(
            "setting[@id='lookandfeel.skin']"), ORIGINAL)

    def test_preview_order(self):
        key = _load_function(UPDATER, '_version_tuple', {}, 'ModularUpdater')
        versions = ['1.0.60', '2.0.0~alpha24', '2.0.0~alpha25', '2.0.0', '2.0.1']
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
        for policy, yes, available in [(None, False, True), ({'age': 8}, True, False)]:
            gui = Mock()
            dialog = gui.Dialog.return_value
            def select(title, choices):
                label = 'סקין Onyx 2.0'
                self.assertEqual(label in choices, available)
                return choices.index(label) if available else -1
            dialog.select.side_effect = select
            dialog.yesno.return_value = yes
            kodi = Mock()
            kodi.getSkinDir.return_value = ORIGINAL
            kodi.getCondVisibility.return_value = False
            ensure, switch = Mock(), Mock()
            guard = types.SimpleNamespace(active_policy=lambda: policy)
            mods = {'resources.libs.patches': types.SimpleNamespace(profile_age_guard=guard),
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

