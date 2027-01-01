"""Kodi 21 keeps everything it was ever asked for in one list and moves that list without a lock while the screen reads it. The
Wizard names a new question in a condition first (resources/libs/common/safe_labels.py), and every file of it that Kodi
starts loads that before anything that reads a label.
"""
import ast
import importlib.util
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

WIZARD = Path(__file__).resolve().parents[1] / 'plugin.program.kodipovilwizard'
SAFE = 'resources/libs/common/safe_labels.py'
MORANSUBS = WIZARD.parent / 'service.subtitles.kodipovilai'


class SafeLabels(unittest.TestCase):
    def setUp(self):
        self.kodi = []
        self.xbmc = types.SimpleNamespace(getInfoLabel=lambda t: self.kodi.append(('read', t)) or 'x',
                                          getCondVisibility=lambda c: self.kodi.append(('named', c)) or False)
        self.load()

    def load(self):
        spec = importlib.util.spec_from_file_location('safe_labels_under_test', WIZARD / SAFE)
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, xbmc=self.xbmc), mock.patch.object(sys, 'dont_write_bytecode', True):
            spec.loader.exec_module(module)
        return module

    def test_a_new_question_is_named_in_a_condition_first(self):
        self.assertEqual(self.xbmc.getInfoLabel('ListItem.Title'), 'x')
        self.assertEqual(self.kodi, [('named', 'String.IsEmpty(ListItem.Title)'), ('read', 'ListItem.Title')])
        self.kodi.clear()
        self.xbmc.getInfoLabel('ListItem.Title')
        self.assertEqual(self.kodi, [('read', 'ListItem.Title')], 'once is enough: Kodi knows it now')

    def test_every_part_of_a_longer_question_is_named(self):
        text = '$INFO[Container(5).ListItem(1).Label,(,)] $ESCINFO[ListItem.Plot] $INFO[Container(5).ListItem(1).Label]'
        self.xbmc.getInfoLabel(text)
        self.assertEqual(self.kodi, [('named', 'String.IsEmpty(Container(5).ListItem(1).Label) | String.IsEmpty(ListItem.Plot)'), ('read', text)])

    def test_nothing_is_named_for_nothing(self):
        for text in ('', 'only words $LOCALIZE[13]'):
            self.xbmc.getInfoLabel(text)
        self.assertEqual([k for k, _ in self.kodi], ['read', 'read'])

    def test_a_second_import_asks_once(self):
        self.load()
        self.xbmc.getInfoLabel('System.BuildVersion')
        self.assertEqual([k for k, _ in self.kodi], ['named', 'read'])

    def loaded(self, name):
        """The Wizard's own modules this file loads, from its first line to its last, wherever the import stands (home_first.py, which
        lets the home's first row go before all the rest, closing.py, which makes sure of Kodi's end when it closes before that row is
        there, and own_folder.py, which opens the app on its own folder: none of them, nor what they load, reads a label)."""
        tree = ast.parse((WIZARD / name).read_text('utf-8'))
        found = [(n.lineno, '%s/%s' % (n.module.replace('.', '/'), a.name)) for n in ast.walk(tree)
                 if isinstance(n, ast.ImportFrom) and (n.module or '').startswith('resources') for a in n.names]
        before = ('resources/libs/patches/home_first', 'resources/libs/common/closing', 'resources/libs/own_folder',
                  'resources/libs/whole_settings')
        for each in before:
            self.assertFalse(self.reads(each + '.py', set()), each)
        return [n for _, n in sorted(found) if n not in before]

    def reads(self, name, seen):
        """Does it, or anything of the Wizard's it may load, read a label?"""
        path = WIZARD / name
        if name in seen or not path.is_file():
            return False
        seen.add(name)
        source = path.read_text('utf-8')
        if 'getInfoLabel' in source and name != SAFE:
            return True
        for package, names in re.findall(r'from (resources[\w.]*) import ([^\n#(]+)', source):
            for n in names.split(','):
                if self.reads('%s/%s.py' % (package.replace('.', '/'), n.split(' as ')[0].strip()), seen):
                    return True
        return False

    def test_every_file_kodi_starts_loads_it_before_anything_that_reads(self):
        addon = (WIZARD / 'addon.xml').read_text('utf-8')
        started = set(re.findall(r'library="(\w+\.py)"', addon))
        for path in list(WIZARD.rglob('*.py')) + list(WIZARD.rglob('*.xml')):
            started |= set(re.findall(r'RunScript\((?:special://home/addons/plugin\.program\.kodipovilwizard/|%s)(\w+\.py)', path.read_text('utf-8', errors='replace')))
        self.assertGreaterEqual(started, {'default.py', 'startup.py', 'profile_bootstrap.py'})
        for name in sorted(started):
            if self.reads(name, set()):
                self.assertEqual(self.loaded(name)[0], SAFE[:-3], name)


class MoranSubs(unittest.TestCase):
    """The subtitles add-on has the same file (0.3.130), and both files Kodi starts of it load it before they do anything."""

    def setUp(self):
        self.xbmc = mock.MagicMock()
        self.xbmc.getInfoLabel = lambda question: 'x'
        fresh = {n: m for n, m in sys.modules.items() if n.split('.')[0] not in ('resources', 'xbmc')}
        fresh.update({n: mock.MagicMock() for n in ('xbmcaddon', 'xbmcgui', 'xbmcplugin', 'xbmcvfs')}, xbmc=self.xbmc)
        for change in (mock.patch.dict(sys.modules, fresh, clear=True), mock.patch.object(sys, 'path', [str(MORANSUBS)] + sys.path),
                       mock.patch.object(sys, 'dont_write_bytecode', True)):
            change.start()
            self.addCleanup(change.stop)

    def run_file(self, name):
        spec = importlib.util.spec_from_file_location('moransubs_' + name, MORANSUBS / (name + '.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def safe(self):
        return getattr(self.xbmc.getInfoLabel, '__name__', '') == 'label'

    def test_it_is_the_wizards_own_file(self):
        code = [ast.parse(p.read_text('utf-8')).body[1:] for p in (WIZARD / SAFE, MORANSUBS / 'resources/lib/safe_labels.py')]
        self.assertEqual(*[[ast.dump(line) for line in lines] for lines in code])

    def test_default_py_loads_it_first(self):
        module, seen = self.run_file('default'), []
        self.assertFalse(self.safe(), 'only when Kodi runs it, not when a test reads it')
        with mock.patch.object(module, '_parse_query', side_effect=lambda: seen.append(self.safe()) or {'action': 'nothing of this name'}):
            module.main()
        self.assertEqual([True], seen)

    def test_the_service_loads_it_first(self):
        seen = []
        handoff = types.SimpleNamespace(maybe_yield=lambda: seen.append(self.safe()) or True)      # (True: the service itself does not start)
        home_first = types.SimpleNamespace(wait=lambda turn, needed: seen.append((turn, needed)) or True)      # (before all else; it reads no label)
        with mock.patch.dict(sys.modules, {'resources.lib.modular_service_handoff': handoff, 'resources.lib.home_first': home_first}):
            import resources.lib
            with mock.patch.object(resources.lib, 'modular_service_handoff', handoff, create=True), mock.patch.object(resources.lib, 'home_first', home_first, create=True):
                self.run_file('service')
        self.assertEqual([(2.5, True), True], seen)


if __name__ == '__main__':
    unittest.main()
