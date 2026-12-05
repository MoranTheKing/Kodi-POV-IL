"""MoranSubs 0.3.116: the playlist timeout goes into the advancedsettings.xml Kodi reads for the profile in use.

Kodi reads one advancedsettings.xml per profile -- the profile's own when it has one, else the master profile's
(ProfileManager::GetUserDataItem). The patcher used to create special://profile/advancedsettings.xml when it was
missing: in a secondary profile, a file with nothing but <playlisttimeout>, which from the next start hid the
master's from that profile -- the build's disableipv6, disablehttp2, imageres and packagefoldersize, and since
Wizard 0.5.57 its curllowspeedtime (the Wizard adds that line to whichever file the profile reads, so it may sit in
the old file too). Now: the master's file unless the profile has a file of its own; such a file that holds only our
lines (and the Wizard's) moves into the master's and is removed.
"""
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mod = _load('playlist_timeout_profiles_test',
            'service.subtitles.kodipovilai/resources/lib/kodi_playlist_timeout_patcher.py')
wizard = _load('stream_reconnect_for_playlist_timeout_test',
               'plugin.program.kodipovilwizard/resources/libs/stream_reconnect.py')

BUILD = (ROOT / 'userdata/advancedsettings.xml').read_bytes().decode('utf-8')     # CRLF, tabs
OUR_BLOCK = '\t<!-- AI_SUBS_PLAYLIST_TIMEOUT_v1 -->\r\n\t<playlisttimeout>0</playlisttimeout>\r\n'
WIZARD_BLOCK = '\t\t<!-- WIZARD_CURL_LOWSPEED_v1 -->\r\n\t\t<curllowspeedtime>5</curllowspeedtime>\r\n'
STUB = mod._DEFAULT_FILE
STUB_WITH_WIZARD = wizard.patched(STUB)[1]


def with_ours(text):
    return text.replace('<advancedsettings>\r\n', '<advancedsettings>\r\n' + OUR_BLOCK, 1)


def with_wizards(text):
    return text.replace('\t<network>\r\n', '\t<network>\r\n' + WIZARD_BLOCK, 1)


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        userdata = Path(tmp.name) / 'userdata'
        (userdata / 'profiles' / 'kid').mkdir(parents=True)
        self.master = userdata / 'advancedsettings.xml'
        self.own = userdata / 'profiles' / 'kid' / 'advancedsettings.xml'

    def secondary(self):
        return mod.ensure_patched(str(self.own), str(self.master))

    def in_master(self):
        return mod.ensure_patched(str(self.master), str(self.master))

    @staticmethod
    def put(path, text):
        path.write_bytes(text.encode('utf-8'))

    @staticmethod
    def read(path):
        return path.read_bytes().decode('utf-8')

    def setting(self, path, name):
        return ElementTree.fromstring(self.read(path)).findtext(name)


class MasterProfileTests(Files):
    def test_the_build_file_gains_the_line_once_byte_for_byte(self):
        self.put(self.master, BUILD)
        self.assertEqual(self.in_master(), 'patched')
        self.assertEqual(self.read(self.master), with_ours(BUILD))
        self.assertEqual(self.in_master(), 'unchanged')

    def test_a_missing_file_is_created(self):
        self.assertEqual(self.in_master(), 'created')
        self.assertEqual(self.read(self.master), STUB)

    def test_a_value_someone_chose_is_kept(self):
        mine = BUILD.replace('\t<cache>', '\t<playlisttimeout>20</playlisttimeout>\r\n\t<cache>', 1)
        self.put(self.master, mine)
        self.assertEqual(self.in_master(), 'already_set')
        self.assertEqual(self.read(self.master), mine)


class SecondaryProfileTests(Files):
    def test_without_a_file_of_its_own_the_masters_is_patched_and_none_is_created(self):
        self.put(self.master, BUILD)
        self.assertEqual(self.secondary(), 'patched')
        self.assertFalse(self.own.exists())
        self.assertEqual(self.read(self.master), with_ours(BUILD))
        self.assertEqual(self.secondary(), 'unchanged')
        self.assertFalse(self.own.exists())

    def test_nothing_anywhere_creates_only_the_masters(self):
        self.assertEqual(self.secondary(), 'created')
        self.assertFalse(self.own.exists())
        self.assertEqual(self.read(self.master), STUB)

    def test_a_file_of_its_own_is_patched_where_it_is(self):
        own = BUILD.replace('<imageres>9999</imageres>', '<imageres>720</imageres>')
        self.put(self.master, BUILD)
        self.put(self.own, own)
        self.assertEqual(self.secondary(), 'patched')
        self.assertEqual(self.read(self.own), with_ours(own))
        self.assertEqual(self.read(self.master), BUILD)


class MoveTests(Files):
    def test_our_old_file_moves_into_the_masters(self):
        self.put(self.master, BUILD)
        self.put(self.own, STUB)
        self.assertEqual(self.secondary(), 'moved')
        self.assertFalse(self.own.exists())
        self.assertEqual(self.read(self.master), with_ours(BUILD))
        self.assertEqual(self.secondary(), 'unchanged')
        self.assertFalse(self.own.exists())

    def test_with_the_wizards_line_it_moves_whole_as_the_wizard_would_write_it(self):
        self.assertEqual(wizard.patched(STUB)[0], 'patched')
        self.put(self.master, BUILD)
        self.put(self.own, STUB_WITH_WIZARD)
        self.assertEqual(self.secondary(), 'moved')
        self.assertFalse(self.own.exists())
        moved = self.read(self.master)
        self.assertEqual(moved, with_wizards(with_ours(BUILD)))
        self.assertEqual(moved, wizard.patched(with_ours(BUILD))[1])     # exactly the Wizard's own insert
        self.assertEqual(wizard.patched(moved), ('already_set', moved))
        self.assertEqual(self.setting(self.master, 'network/disableipv6'), 'true')

    def test_a_crlf_copy_of_our_old_file_is_ours_too(self):
        self.put(self.master, BUILD)
        self.put(self.own, STUB_WITH_WIZARD.replace('\n', '\r\n'))
        self.assertEqual(self.secondary(), 'moved')
        self.assertEqual(self.setting(self.master, 'network/curllowspeedtime'), '5')

    def test_a_value_already_in_the_masters_wins(self):
        mine = BUILD.replace('\t<network>\r\n', '\t<network>\r\n\t\t<curllowspeedtime>10</curllowspeedtime>\r\n', 1)
        mine = mine.replace('\t<cache>', '\t<playlisttimeout>20</playlisttimeout>\r\n\t<cache>', 1)
        self.put(self.master, mine)
        self.put(self.own, STUB_WITH_WIZARD)
        self.assertEqual(self.secondary(), 'moved')
        self.assertFalse(self.own.exists())
        self.assertEqual(self.read(self.master), mine)

    def test_a_master_without_network_gets_one(self):
        master = '<advancedsettings>\n  <imageres>720</imageres>\n</advancedsettings>\n'
        self.put(self.master, master)
        self.put(self.own, STUB_WITH_WIZARD)
        self.assertEqual(self.secondary(), 'moved')
        self.assertEqual(self.setting(self.master, 'network/curllowspeedtime'), '5')
        self.assertEqual(self.setting(self.master, 'imageres'), '720')
        self.assertEqual(self.setting(self.master, 'playlisttimeout'), '0')
        self.assertEqual(wizard.patched(self.read(self.master))[0], 'already_set')

    def test_a_missing_master_file_is_created_with_both(self):
        self.put(self.own, STUB_WITH_WIZARD)
        self.assertEqual(self.secondary(), 'moved')
        self.assertFalse(self.own.exists())
        self.assertEqual(self.setting(self.master, 'playlisttimeout'), '0')
        self.assertEqual(self.setting(self.master, 'network/curllowspeedtime'), '5')

    def test_an_odd_master_network_moves_our_line_and_leaves_the_wizards_to_the_wizard(self):
        master = '<advancedsettings>\n\t<network/>\n</advancedsettings>\n'
        self.put(self.master, master)
        self.put(self.own, STUB_WITH_WIZARD)
        self.assertEqual(self.secondary(), 'moved')
        self.assertEqual(self.setting(self.master, 'playlisttimeout'), '0')
        self.assertIsNone(self.setting(self.master, 'network/curllowspeedtime'))
        self.assertEqual(wizard.patched(self.read(self.master))[0], 'unmatched')   # the Wizard's own rule agrees

    def test_a_master_that_does_not_parse_keeps_the_old_file(self):
        self.put(self.master, '<advancedsettings><network></advancedsettings>')
        self.put(self.own, STUB)
        self.assertEqual(self.secondary(), 'unmatched')
        self.assertEqual(self.read(self.own), STUB)
        self.assertEqual(self.read(self.master), '<advancedsettings><network></advancedsettings>')

    def test_a_failed_removal_says_so(self):
        self.put(self.master, BUILD)
        self.put(self.own, STUB)
        with mock.patch.object(mod.os, 'remove', side_effect=OSError('busy')):
            self.assertEqual(self.secondary(), 'move_failed')
        self.assertTrue(self.own.exists())
        self.assertEqual(self.read(self.master), with_ours(BUILD))
        self.assertEqual(self.secondary(), 'moved')

    def test_a_file_changed_meanwhile_is_not_removed(self):
        mine = STUB.replace('</advancedsettings>', '  <imageres>720</imageres>\n</advancedsettings>')
        self.put(self.master, BUILD)
        self.put(self.own, STUB_WITH_WIZARD)
        with mock.patch.object(mod, '_carry_lowspeed', side_effect=lambda *a: self.put(self.own, mine)):
            self.assertEqual(self.secondary(), 'move_failed')
        self.assertEqual(self.read(self.own), mine)


class NotOursTests(Files):
    OTHERS = {
        'a value someone changed': STUB.replace('>0<', '>20<'),
        'another setting beside ours': STUB.replace('</advancedsettings>', '  <imageres>720</imageres>\n</advancedsettings>'),
        'no marker': STUB.replace('  <!-- AI_SUBS_PLAYLIST_TIMEOUT_v1 -->\n', ''),
        'a comment of someone else': STUB.replace('</advancedsettings>', '  <!-- mine -->\n</advancedsettings>'),
        'the Wizard line changed': STUB_WITH_WIZARD.replace('>5<', '>7<'),
        'the Wizard line without its marker': STUB_WITH_WIZARD.replace('<!-- WIZARD_CURL_LOWSPEED_v1 -->', ''),
        'more in network': STUB_WITH_WIZARD.replace('</network>', '\t<disableipv6>true</disableipv6>\n\t</network>'),
        'an attribute': STUB.replace('<playlisttimeout>', '<playlisttimeout unit="s">'),
        'only the Wizard line': wizard._NEW_FILE,
    }

    def test_our_old_file_is_recognised_in_both_shapes(self):
        self.assertEqual(mod._ours_only(STUB), {'playlisttimeout': '0'})
        self.assertEqual(mod._ours_only(STUB_WITH_WIZARD), {'playlisttimeout': '0', 'curllowspeedtime': '5'})

    def test_anything_else_stays_where_it_is(self):
        for name, text in self.OTHERS.items():
            with self.subTest(name):
                self.assertIsNone(mod._ours_only(text))
                self.put(self.master, BUILD)
                self.put(self.own, text)
                self.assertNotEqual(self.secondary(), 'moved')
                self.assertTrue(self.own.exists())
                self.assertEqual(self.read(self.master), BUILD)


class PathTests(unittest.TestCase):
    def test_kodis_two_folders(self):
        fake = mock.Mock()
        fake.translatePath.side_effect = lambda p: {'special://profile/': '/k/userdata/profiles/kid/',
                                                    'special://masterprofile/': '/k/userdata/'}[p]
        with mock.patch.object(mod, 'xbmcvfs', fake):
            self.assertEqual(mod._paths(), (os.path.join('/k/userdata/profiles/kid/', 'advancedsettings.xml'),
                                            os.path.join('/k/userdata/', 'advancedsettings.xml')))

    def test_without_kodi_nothing_is_written(self):
        with mock.patch.object(mod, 'xbmcvfs', None):
            self.assertEqual(mod.ensure_patched(), 'no_profile')

    def test_never_raises(self):
        with mock.patch.object(mod, '_patch_or_create', side_effect=RuntimeError('x')):
            self.assertEqual(mod.ensure_patched('', '/nowhere/advancedsettings.xml'), 'unmatched')


if __name__ == '__main__':
    unittest.main()
