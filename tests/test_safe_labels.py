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
        """The Wizard's own modules this file loads, from its first line to its last, wherever the import stands."""
        tree = ast.parse((WIZARD / name).read_text('utf-8'))
        found = [(n.lineno, '%s/%s' % (n.module.replace('.', '/'), a.name)) for n in ast.walk(tree)
                 if isinstance(n, ast.ImportFrom) and (n.module or '').startswith('resources') for a in n.names]
        return [n for _, n in sorted(found)]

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
            started |= set(re.findall(r'RunScript\(special://home/addons/plugin\.program\.kodipovilwizard/(\w+\.py)', path.read_text('utf-8', errors='replace')))
        self.assertGreaterEqual(started, {'default.py', 'startup.py', 'profile_bootstrap.py'})
        for name in sorted(started):
            if self.reads(name, set()):
                self.assertEqual(self.loaded(name)[0], SAFE[:-3], name)


if __name__ == '__main__':
    unittest.main()
