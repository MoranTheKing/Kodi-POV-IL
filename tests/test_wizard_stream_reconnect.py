"""Wizard 0.5.57: a film no longer closes about half a minute after a long pause.

A viewer, Dec 2026 (Android TV, AllDebrid, 4K remux): after pauses of 99 s and 118 s the film played on for ~22 s
from Kodi's cache and closed -- "Timeout was reached(28)" then "source read didn't return any data before eof!".
Kodi retries a failed read only while its cache still has film; with curllowspeedtime 20 the dead connection was
found 26-27 s after the resume, the cache already empty. advancedsettings.xml gains <curllowspeedtime>5 under
<network>, once, keeping the rest of the file byte for byte and a value someone already chose.
"""
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'stream_reconnect_test', ROOT / 'plugin.program.kodipovilwizard/resources/libs/stream_reconnect.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

BUILD = (ROOT / 'userdata/advancedsettings.xml').read_text('utf-8')
LINE = '<curllowspeedtime>5</curllowspeedtime>'


def value(text):
    return ElementTree.fromstring(text.lstrip('﻿')).findtext('network/curllowspeedtime')


class PatchedTests(unittest.TestCase):
    def check_added(self, text):
        status, new = mod.patched(text)
        self.assertEqual(status, 'patched')
        self.assertEqual(value(new), '5')
        self.assertEqual(new.replace(self.insert_of(text, new), '', 1), text)   # nothing else changed
        self.assertEqual(mod.patched(new), ('already_set', new))               # once
        return new

    @staticmethod
    def insert_of(old, new):
        for i, (a, b) in enumerate(zip(old, new)):
            if a != b:
                return new[i:i + len(new) - len(old)]
        return new[len(old):]

    def test_build_file_gets_the_line_inside_network(self):
        new = self.check_added(BUILD)
        lines = new.splitlines()
        i = next(n for n, line in enumerate(lines) if line.strip() == '<network>')
        self.assertEqual(lines[i + 1], '\t\t<!-- %s -->' % mod.MARKER)
        self.assertEqual(lines[i + 2], '\t\t' + LINE)
        self.assertEqual(lines[i + 3].strip()[:14], '<disablehttp2>')

    def test_viewer_file_crlf_and_spaces(self):
        text = BUILD.replace('\n', '\r\n').replace('\t', '  ')
        text = text.replace('<advancedsettings>', '<advancedsettings>\r\n  <!-- AI_SUBS_PLAYLIST_TIMEOUT_v1 -->\r\n'
                                                  '  <playlisttimeout>0</playlisttimeout>', 1)
        new = self.check_added(text)
        self.assertIn('\r\n    ' + LINE + '\r\n', new)
        self.assertNotIn('\n' + LINE, new.replace('\r\n', ''))
        self.assertEqual(new.count('\n'), new.count('\r\n'))

    def test_no_network_section(self):
        text = '<advancedsettings>\n  <cache>\n    <readfactor>10</readfactor>\n  </cache>\n</advancedsettings>\n'
        new = self.check_added(text)
        self.assertIn('<advancedsettings>\n  <network>\n    <!-- %s -->\n    %s\n  </network>\n  <cache>'
                      % (mod.MARKER, LINE), new)

    def test_empty_network_and_one_line_file(self):
        self.check_added('<advancedsettings>\n\t<network>\n\t</network>\n</advancedsettings>\n')
        self.check_added('<advancedsettings><network><disableipv6>true</disableipv6></network></advancedsettings>')
        self.check_added('<advancedsettings></advancedsettings>')

    def test_bom_and_declaration(self):
        new = self.check_added('﻿<?xml version="1.0" encoding="UTF-8"?>\n<advancedsettings>\n\t<network>\n'
                               '\t\t<curlretries>2</curlretries>\n\t</network>\n</advancedsettings>\n')
        self.assertTrue(new.startswith('﻿<?xml'))

    def test_commented_out_examples_are_not_settings(self):
        text = ('<advancedsettings>\n\t<!-- <network><curllowspeedtime>60</curllowspeedtime></network> -->\n'
                '\t<network>\n\t\t<disableipv6>true</disableipv6>\n\t</network>\n</advancedsettings>\n')
        new = self.check_added(text)
        self.assertIn('<!-- <network><curllowspeedtime>60</curllowspeedtime></network> -->', new)

    def test_someones_value_is_kept(self):
        for chosen in ('<curllowspeedtime>60</curllowspeedtime>', '<curllowspeedtime />',
                       '<curllowspeedtime>20</curllowspeedtime>'):
            text = '<advancedsettings>\n\t<network>\n\t\t%s\n\t</network>\n</advancedsettings>\n' % chosen
            self.assertEqual(mod.patched(text), ('already_set', text))

    def test_left_alone_when_unsure(self):
        for text, status in (('<advancedsettings><network>', 'bad_xml'), ('', 'bad_xml'),
                             ('<settings><network/></settings>', 'bad_xml'),
                             ('<advancedsettings><network/></advancedsettings>', 'unmatched'),
                             ('<advancedsettings><network></network><network></network></advancedsettings>', 'unmatched'),
                             ('<advancedsettings><pvr><network>1</network></pvr><network></network></advancedsettings>',
                              'unmatched')):
            self.assertEqual(mod.patched(text), (status, text), text)


class EnsureTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='stream-reconnect-')
        self.path = os.path.join(self.dir, 'advancedsettings.xml')

    def read(self):
        with open(self.path, encoding='utf-8', newline='') as handle:
            return handle.read()

    def test_patch_then_already_set(self):
        with open(self.path, 'w', encoding='utf-8', newline='') as handle:
            handle.write(BUILD.replace('\n', '\r\n'))
        self.assertEqual(mod.ensure(self.path), 'patched')
        self.assertEqual(value(self.read()), '5')
        before = self.read()
        self.assertEqual(mod.ensure(self.path), 'already_set')
        self.assertEqual(self.read(), before)
        self.assertEqual(sorted(os.listdir(self.dir)), ['advancedsettings.xml'])

    def test_created_when_missing(self):
        self.assertEqual(mod.ensure(self.path), 'created')
        self.assertEqual(value(self.read()), '5')
        self.assertEqual(mod.ensure(self.path), 'already_set')

    def test_broken_file_untouched(self):
        with open(self.path, 'w', encoding='utf-8', newline='') as handle:
            handle.write('<advancedsettings><cache>')
        self.assertEqual(mod.ensure(self.path), 'bad_xml')
        self.assertEqual(self.read(), '<advancedsettings><cache>')

    def test_no_path(self):
        self.assertEqual(mod.ensure(''), 'no_profile')


class ProfileTests(unittest.TestCase):
    """Kodi reads the profile's own advancedsettings.xml if it has one, else the master's (GetUserDataItem)."""

    def setUp(self):
        base = tempfile.mkdtemp(prefix='stream-reconnect-profiles-')
        self.master = os.path.join(base, 'userdata', 'advancedsettings.xml')
        self.profile = os.path.join(base, 'userdata', 'profiles', 'kid', 'advancedsettings.xml')
        os.makedirs(os.path.dirname(self.profile))

    def write(self, path, text):
        with open(path, 'w', encoding='utf-8', newline='') as handle:
            handle.write(text)

    def test_profile_without_its_own_file_patches_the_master(self):
        self.write(self.master, BUILD)
        path = mod._path(self.profile, self.master)
        self.assertEqual(path, self.master)
        self.assertEqual(mod.ensure(path), 'patched')
        self.assertFalse(os.path.exists(self.profile))
        with open(self.master, encoding='utf-8') as handle:
            self.assertEqual(value(handle.read()), '5')

    def test_profile_with_its_own_file_patches_that_file(self):
        self.write(self.master, BUILD)
        self.write(self.profile, '<advancedsettings>\n\t<network>\n\t</network>\n</advancedsettings>\n')
        path = mod._path(self.profile, self.master)
        self.assertEqual(path, self.profile)
        self.assertEqual(mod.ensure(path), 'patched')
        with open(self.master, encoding='utf-8', newline='') as handle:
            self.assertEqual(handle.read(), BUILD)

    def test_nothing_anywhere_creates_only_the_master(self):
        path = mod._path(self.profile, self.master)
        self.assertEqual(mod.ensure(path), 'created')
        self.assertTrue(os.path.isfile(self.master))
        self.assertFalse(os.path.exists(self.profile))

    def test_master_profile_itself(self):
        self.write(self.master, BUILD)
        self.assertEqual(mod._path(self.master, self.master), self.master)


if __name__ == '__main__':
    unittest.main()
