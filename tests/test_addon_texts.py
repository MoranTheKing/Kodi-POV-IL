"""An add-on that came into an open Kodi has its texts at once (Wizard 0.5.123, Account Manager 1.2.3; 31 Dec 2026).

Kodi reads the texts of an add-on when it starts. Otaku, added from the menu of the Kodi 22 app, showed "airing_calendar"
and "trending" in place of the names in its menu until the next start."""
import importlib.util
import pathlib
import re
import runpy
import tempfile
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
LIBS = ROOT / 'plugin.program.kodipovilwizard/resources/libs'
PO = '''msgid ""
msgstr ""
"Language: en\\n"

msgctxt "#30000"
msgid "Last Watched"
msgstr ""

msgctxt "#30001"
msgid ""
"Copy the \\"code\\"[CR]"
"here\\nand there"
msgstr ""
'''


def module():
    spec = importlib.util.spec_from_file_location('povil_addon_texts_under_test', LIBS / 'patches/addon_texts.py')
    found = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


class Texts(unittest.TestCase):
    def setUp(self):
        self.texts = module()
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.file = pathlib.Path(self.folder.name) / self.texts.FILE
        self.file.parent.mkdir(parents=True)
        self.file.write_text(PO, encoding='utf-8')

    def test_kodi_that_knows_is_believed_and_the_file_is_not_read(self):
        self.file.unlink()
        text = self.texts.with_own(lambda number: 'נצפה לאחרונה', self.folder.name)
        self.assertEqual(text(30000), 'נצפה לאחרונה')

    def test_kodi_that_has_none_yet(self):
        text = self.texts.with_own(lambda number: '', self.folder.name)
        self.assertEqual(text(30000), 'Last Watched')
        self.assertEqual(text(30001), 'Copy the "code"[CR]here\nand there')
        self.assertEqual(text(31234), '')

    def test_it_is_read_once(self):
        text = self.texts.with_own(lambda number: '', self.folder.name)
        text(30000)
        self.file.unlink()
        self.assertEqual(text(30000), 'Last Watched')

    def test_no_such_file(self):
        self.file.unlink()
        self.assertEqual(self.texts.with_own(lambda number: '', self.folder.name)(30000), '')

    def test_otaku_asks_this_way(self):
        patch, = [p for p in runpy.run_path(str(LIBS / 'patches/patches_config.py'))['PATCH_CONFIG'] if p['id'] == 'otaku_texts']
        self.assertTrue(patch['optional'])
        addon = types.SimpleNamespace(getLocalizedString=lambda number: '', getAddonInfo=lambda what: self.folder.name)
        kodi = types.SimpleNamespace(translatePath=lambda path: path if 'special://' not in path else str(LIBS / 'patches'))
        import sys
        from unittest import mock
        scope = {'ADDON': addon}
        with mock.patch.dict(sys.modules, {'xbmcvfs': kodi}), mock.patch.object(sys, 'path', list(sys.path)):
            sys.modules.pop('addon_texts', None)
            exec(patch['anchor'] + '\n' + patch['hook'], scope)
        self.assertEqual(scope['language'](30000), 'Last Watched')


class HooksAtOnce(unittest.TestCase):
    def test_only_the_hooks_of_what_came(self):
        import sys
        from unittest import mock
        from test_provisioning_gate import _load_function
        ran = []
        engine = types.SimpleNamespace(_raw_config=0, _normalize_patches=lambda raw: [{'addon_id': 'a', 'n': 1}, {'addon_id': 'b', 'n': 2}, {'addon_id': 'a', 'n': 3}], run=ran.extend)
        libs = types.SimpleNamespace(patch_engine=types.SimpleNamespace(PatchEngine=lambda: engine))
        with mock.patch.dict(sys.modules, {'resources.libs': libs}):
            _load_function(LIBS / 'live_update.py', 'hooks_in', {})(['a'])
        self.assertEqual([p['n'] for p in ran], [1, 3])


class AccountManager(unittest.TestCase):
    def test_its_account_details(self):
        """'' % name is an error: whoever had just added it saw nothing in place of the account's details."""
        source = (ROOT / 'script.module.acctmgr/lib/acctmgr/modules/control.py').read_text(encoding='utf-8')
        part = source[source.index('def getLangString(id):'):source.index('def sleep(time):')]
        for knows, wanted in (('', 'Username: %s'), ('שם: %s', 'שם: %s')):
            addon = types.SimpleNamespace(getLocalizedString=lambda number: knows, getAddonInfo=lambda what: str(ROOT / 'script.module.acctmgr'))
            scope = {'re': re, 'xbmcvfs': types.SimpleNamespace(translatePath=lambda path: path), '_acctmgr': lambda: addon}
            exec(part, scope)
            self.assertIn(wanted.split(':')[0], scope['lang'](40036))
            self.assertIn('dana', scope['lang'](40036) % 'dana')
        self.assertEqual(scope['lang'](99999), 'שם: %s')
        self.assertRegex(source, r'(?m)^import re$')


if __name__ == '__main__':
    unittest.main()
