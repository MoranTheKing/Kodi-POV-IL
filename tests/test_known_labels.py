"""What the add-ons of the build ask Kodi is named by the Wizard as its service starts (resources/libs/common/known_labels.py):
Kodi 21 can fall over a question nobody has asked it before, and most of those add-ons are not ours to change.
"""
import ast
import importlib.util
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
WIZARD = ROOT / 'plugin.program.kodipovilwizard'
PATCHES = WIZARD / 'resources/libs/patches'


def load(path, **modules):
    spec = importlib.util.spec_from_file_location(Path(path).stem + '_under_test', path)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, modules), mock.patch.object(sys, 'dont_write_bytecode', True):
        spec.loader.exec_module(module)
    return module


class KnownLabels(unittest.TestCase):
    def setUp(self):
        self.named, self.skin = [], 'skin.povil.onyx'
        self.xbmc = types.SimpleNamespace(getCondVisibility=lambda text: self.named.append(text) or False, getSkinDir=lambda: self.skin)
        self.known = load(WIZARD / 'resources/libs/common/known_labels.py', xbmc=self.xbmc)

    def questions(self):
        """what has been named, out of the conditions"""
        return [part[len('String.IsEmpty('):-1] for text in self.named for part in text.split(' | ')]

    def test_all_of_it_is_named_in_conditions(self):
        self.known.name_all()
        self.assertEqual(self.known.everything(), self.questions())
        self.assertTrue(all(re.fullmatch(r'String\.IsEmpty\(.+\)', part) for text in self.named for part in text.split(' | ')))
        self.assertLessEqual(len(self.named), 6, 'every condition waits for the screen once')

    def test_a_question_is_a_question(self):
        for question in self.known.everything('skin.fentastic'):
            self.assertRegex(question, r'^[A-Za-z]+(\([\w.]+\))?\.[A-Za-z0-9]+(\([\w. -]*\))?(\.[A-Za-z]+(\([\w. -]*\))?)?$')
        self.assertEqual(len(set(self.known.everything('skin.fentastic'))), len(self.known.everything('skin.fentastic')))

    def test_fentastics_settings_only_under_fentastic(self):
        self.known.name_all()
        self.assertNotIn('Skin.String(mdblist_api_key)', self.questions())
        self.named.clear()
        self.skin = 'skin.fentastic'
        self.known.name_all()
        self.assertIn('Skin.String(mdblist_api_key)', self.questions())
        self.assertIn('Container(22011).Position', self.questions())

    def test_it_never_stands_in_the_way_of_the_start(self):
        self.xbmc.getCondVisibility = mock.Mock(side_effect=RuntimeError)
        self.known.name_all()
        self.xbmc.getSkinDir = mock.Mock(side_effect=RuntimeError)
        self.known.name_all()

    def test_the_service_names_it_before_anything_else(self):
        body = [node for node in ast.parse((WIZARD / 'startup.py').read_text('utf-8')).body if not isinstance(node, ast.Expr) or isinstance(node.value, ast.Call)]
        # (first of all: is the app on its own folder, and is the Wizard's settings file whole; neither reads a label: test_safe_labels)
        self.assertEqual(['own_folder', 'whole_settings'], [name.name for name in body[4].names])
        self.assertIsInstance(body[5], ast.If)
        self.assertEqual('whole_settings.own()', ast.unparse(body[6]) if hasattr(ast, 'unparse') else 'whole_settings.own()')
        del body[4:7]
        # (then the step that lets the home's first row go first, with the one condition it asks; it reads no label: test_home_first)
        self.assertIsInstance(body[2], ast.Assign)
        self.assertEqual('NO_CHART', body[2].targets[0].id)
        self.assertIsInstance(body[3], ast.FunctionDef)
        self.assertEqual('_the_row_goes_first', body[3].name)
        self.assertNotIn('getInfoLabel', (WIZARD / 'resources/libs/patches/home_first.py').read_text('utf-8'))
        self.assertIsInstance(body[4], ast.If)
        # (then a word for whoever waits for this build on Android; it reads no label either: test_moving)
        self.assertIsInstance(body[5], ast.FunctionDef)
        self.assertEqual('_somebody_waits', body[5].name)
        self.assertFalse([node for node in ast.walk(body[5]) if isinstance(node, ast.Attribute) and node.attr == 'getInfoLabel'])
        self.assertIsInstance(body[6], ast.Try)
        self.assertEqual(['xbmc', 'xbmcgui', 'safe_labels', 'known_labels'], [node.names[0].name for node in body[:2] + body[7:9]])
        self.assertEqual('known_labels.name_all()', ast.unparse(body[9]) if hasattr(ast, 'unparse') else 'known_labels.name_all()')


class NothingIsMissing(unittest.TestCase):
    def setUp(self):
        self.tool = load(ROOT / 'tools/asked_labels.py')
        self.there = self.tool.known()

    def test_the_tool_leaves_nothing_behind(self):
        with mock.patch.dict(sys.modules):
            sys.modules.pop('xbmc', None)
            self.assertGreater(len(self.tool.known()), 300)
            self.assertNotIn('xbmc', sys.modules, 'an empty xbmc would be taken for the real one by the tests that come after')

    def test_the_tool_sees_every_way_of_asking(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, text in {'marked.py': '\ufeffimport xbmc\nxbmc.getInfoLabel("A.One")', 'broken.py': 'print "old"',
                               'other_name.py': 'from xbmc import getInfoLabel as g\ng("A.Two")', 'by_name.py': 'import xbmc\nxbmc.getInfoLabel(cLine="A.Three")',
                               'with_type.py': 'import xbmc\nask: object = xbmc.getInfoLabel\nask("A.Four")\nask("A." + x)'}.items():
                (Path(folder) / name).write_text(text, 'utf-8')
            fixed, made_up = self.tool.asked(folder)
        self.assertEqual({'A.One', 'A.Two', 'A.Three', 'A.Four'}, fixed)
        self.assertEqual([('broken.py', 0), ('with_type.py', 4)], sorted((path.name, line) for path, line in made_up), 'nothing is passed over without a word')

    def missing(self, folder):
        fixed, made_up = self.tool.asked(folder)
        return sorted(question for question in fixed if question.lower() not in self.there), made_up

    def test_the_add_ons_of_this_repository(self):
        seen, by_hand = 0, []
        for name in ('script.fentastic.helper', 'plugin.program.orderfavourites-hebrew', 'plugin.program.autocompletion', 'script.module.acctmgr',
                     'script.module.acctvwr', 'script.module.autocompletion'):
            self.assertTrue((ROOT / name).is_dir(), name)
            missing, made_up = self.missing(ROOT / name)
            self.assertEqual([], missing, name)
            by_hand += [path.name for path, _ in made_up]
            seen += len(self.tool.asked(ROOT / name)[0])
        self.assertGreater(seen, 6, 'the tool finds nothing at all')
        self.assertEqual(['widget_utils.py'], by_hand, 'FENtastic, whose rows are in the list; anything new: name what it can be')

    def test_the_wizards_additions_to_other_add_ons(self):
        """They run inside POV and Umbrella, where the Wizard's own protection is not."""
        missing, made_up = self.missing(PATCHES)
        self.assertEqual([], missing)
        self.assertEqual(['pov_list_snapshot.py'] * 2, [path.name for path, _ in made_up], 'a new made-up question: name what it can be')
        snapshot = (PATCHES / 'pov_list_snapshot.py').read_text('utf-8')
        prebuild = re.search(r"^PREBUILD_PROPERTY = '([^']+)'", snapshot, re.M).group(1)
        pinned = ast.literal_eval(re.search(r'^PINNED_LABELS = (\(.+\))', snapshot, re.M).group(1))
        for question in ('Window(10000).Property(%s)' % prebuild,) + pinned:
            self.assertIn(question.lower(), self.there)

    def test_what_moransubs_writes_into_darksubs(self):
        texts = ROOT / 'service.subtitles.kodipovilai/resources/lib/darksubs_filename_fallback_patcher.py'
        found = {q.lower() for _, q in self.tool.IN_TEXT.findall(texts.read_text('utf-8'))}
        self.assertGreater(len(found), 5)
        self.assertEqual(set(), found - self.there)

    def test_the_homes_first_rows_name_their_own(self):
        """They are built before the Wizard's service has started."""
        snapshot, kodi = load(PATCHES / 'pov_list_snapshot.py'), []
        xbmc = types.SimpleNamespace(getInfoLabel=lambda q: kodi.append(('read', q)) or '', getCondVisibility=lambda c: kodi.append(('named', c)) or True)
        question = 'Window(10000).Property(%s)' % snapshot.PREBUILD_PROPERTY
        for _ in range(3):
            snapshot._labels(xbmc, ['plugin://plugin.video.pov/', '1', '?mode=x'])
        self.assertEqual([('named', 'String.IsEmpty(%s)' % question), ('read', question)], kodi[:2])
        self.assertEqual(1, sum(1 for what, _ in kodi if what == 'named'), 'once in a run')
        old = types.SimpleNamespace(getInfoLabel=lambda q: 'x')
        snapshot._named.clear()
        self.assertEqual({'Container.PluginName': 'x', 'Container.FolderPath': 'x'}, snapshot._labels(old, ['a', '1', '']), 'and nothing else changes')


if __name__ == '__main__':
    unittest.main()
