"""What the viewer set in the skin comes back when Kodi could not read the file (skin_keeper.py, Wizard 0.5.110)."""
import importlib.util
import os
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

FILE = Path(__file__).resolve().parents[1] / 'plugin.program.kodipovilwizard/resources/libs/skin_keeper.py'
SKIN = 'skin.povil.onyx'


class Kodi:
    """A skin's settings the way Kodi keeps them: in memory, written over the file, read again when the skin is loaded."""
    def __init__(self, root):
        self.root, self.props, self.told, self.busy, self.disk = Path(root), {}, [], False, 'good'
        self.file = self.root / 'addon_data' / SKIN / 'settings.xml'
        self.file.parent.mkdir(parents=True)
        self.log = self.root / 'kodi.log'
        self.log.write_text('started\n', encoding='utf-8')
        self.now, self.stamp = {}, 1000
        window = types.SimpleNamespace(getProperty=lambda k: self.props.get(k, ''), setProperty=self.props.__setitem__)
        self.modules = {
            'xbmc': types.SimpleNamespace(getSkinDir=lambda: SKIN, executebuiltin=self.do, log=lambda *a: None, LOGWARNING=2, getCondVisibility=self.asked),
            'xbmcgui': types.SimpleNamespace(Window=lambda n: window),
            'xbmcvfs': types.SimpleNamespace(translatePath=lambda p: str(self.root / p.replace('special://profile/', '').replace('special://logpath/', '')))}
        self.wizard_starts()

    def wizard_starts(self):
        with patch.dict(sys.modules, self.modules):
            spec = importlib.util.spec_from_file_location('skin_keeper_under_test', FILE)
            self.keeper = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.keeper)

    def asked(self, what):
        if what.startswith('Skin.HasSetting('):
            return self.now.get(what[16:-1], ('', ''))[1] == 'true'
        return not self.busy

    def write(self):
        if self.disk == 'locked':
            return
        root = ET.Element('settings')
        for name, (kind, value) in self.now.items():
            ET.SubElement(root, 'setting', id=name, type=kind).text = value
        ET.ElementTree(root).write(self.file, encoding='utf-8')
        if self.disk == 'full':
            self.file.write_bytes(b'')
        self.touch()

    def touch(self):
        self.stamp += 10
        os.utime(self.file, (self.stamp, self.stamp))

    def load(self):
        """The skin is loaded anew: what cannot be read is refused, and Kodi goes on with nothing."""
        try:
            self.now = {n.get('id'): (n.get('type'), n.text or '') for n in ET.parse(self.file).getroot()}
        except ET.ParseError:
            with open(self.log, 'a', encoding='utf-8') as log:
                log.write('error <general>: CAddon[%s]: failed to load addon settings from special://profile/addon_data/%s/settings.xml\n' % (SKIN, SKIN))
            self.now = {}

    def cut(self):
        self.file.write_bytes(self.file.read_bytes()[:40])
        self.touch()

    def do(self, command, wait=False):
        self.told.append(command)
        if command == 'ReloadSkin()':
            return self.load()
        if command.startswith('Skin.SetBool('):
            self.now[command[13:-1]] = ('bool', 'true')
        elif command.startswith('Skin.SetString('):
            name, value = command[15:-1].split(',', 1)
            self.now[name] = ('string', value[1:-1].replace('\\"', '"').replace('\\\\', '\\'))
        elif command.startswith('Skin.Reset('):
            self.now[command[11:-1]] = (self.now[command[11:-1]][0], 'false' if self.now[command[11:-1]][0] == 'bool' else '')
        self.write()

    def refuse(self, then=None):
        """A load that meets half a file; `then`: what the skin itself sets afterwards."""
        self.cut()
        self.load()
        if then:
            self.now = dict(then)
            self.write()

    def look(self, times=1):
        return [self.keeper.look() for _ in range(times)]


class SkinKeeper(unittest.TestCase):
    MINE = {'POVILRow_movies_1_path': ('string', 'plugin://plugin.video.pov/?mode=a&name=x, "y" (z)\\'), 'Night5': ('bool', 'true'), 'Quiet': ('bool', 'false'), 'Gone': ('string', '')}

    def setUp(self):
        raw = tempfile.TemporaryDirectory()
        self.addCleanup(raw.cleanup)
        self.kodi = Kodi(raw.name)
        self.kodi.now = dict(self.MINE)
        self.kodi.write()
        self.assertEqual(self.kodi.look(2), [False, False])     # marked, and then copied
        self.copy = self.kodi.root / 'addon_data/plugin.program.kodipovilwizard/skin_settings' / (SKIN + '.xml')
        self.assertEqual(self.copy.read_bytes(), self.kodi.file.read_bytes())
        self.again = Path(str(self.copy) + '.again')
        self.kodi.told.clear()

    def mine(self):
        return {k: v for k, v in self.kodi.now.items() if k != 'POVILKept'}

    def test_it_all_comes_back_and_the_skin_is_drawn_anew_once(self):
        self.kodi.refuse({'Starts': ('string', '1'), 'Quiet': ('bool', 'true'), 'Gone': ('string', 'the default')})
        self.assertEqual(self.kodi.look(), [True])
        self.assertEqual(self.mine(), dict(self.MINE, Starts=('string', '1')))
        self.assertNotIn('ReloadSkin()', self.kodi.told)    # not in the half second in which Kodi writes it
        self.kodi.busy = True
        self.kodi.look(5)
        self.assertNotIn('ReloadSkin()', self.kodi.told)
        self.kodi.busy = False
        self.kodi.look(5)
        self.assertEqual(self.kodi.told.count('ReloadSkin()'), 1)
        self.assertEqual(self.mine(), dict(self.MINE, Starts=('string', '1')))

    def test_a_file_that_stays_cut(self):
        self.kodi.refuse()
        self.assertEqual(self.kodi.look(), [True])
        self.assertEqual(self.mine(), {k: v for k, v in self.MINE.items() if v[1] not in ('', 'false')})

    def test_the_file_became_whole_again_but_kodi_holds_nothing(self):
        """The race itself: the skin read half of what Kodi had not finished writing."""
        whole = self.kodi.file.read_bytes()
        self.kodi.refuse()
        self.kodi.file.write_bytes(whole)
        self.kodi.touch()
        self.assertEqual(self.kodi.look(), [True])
        self.assertEqual(self.mine(), {k: v for k, v in self.MINE.items() if v[1] not in ('', 'false')})

    def test_a_disk_that_takes_nothing_does_not_make_the_screen_blink(self):
        for disk in ('full', 'locked'):
            with self.subTest(disk):
                self.setUp()
                self.kodi.disk = disk
                self.kodi.refuse()
                self.kodi.look(30)
                self.assertNotIn('ReloadSkin()', self.kodi.told)
                self.assertEqual(self.mine()['Night5'], ('bool', 'true'), 'in memory it is all there')
                self.kodi.load()                            # whatever loads the skin now: it is not brought back for ever
                self.kodi.wizard_starts()
                self.kodi.look(30)
                self.assertEqual(self.kodi.told.count('ReloadSkin()'), 0)
                self.assertLess(len(self.kodi.told), 8, self.kodi.told)
                self.assertIn(b'Night5', self.copy.read_bytes())

    def test_a_second_time_in_one_session_waits_for_the_next_start(self):
        self.kodi.refuse()
        self.kodi.look(5)
        good = self.copy.read_bytes()
        self.kodi.told.clear()
        self.kodi.refuse({'Starts': ('string', '2')})
        self.assertEqual(self.kodi.look(20), [False] * 20)
        self.assertEqual(self.kodi.told, [])
        self.assertEqual(self.copy.read_bytes(), good, 'what is left of them never takes the good copy\'s place')
        self.kodi.log.write_text('started\n', encoding='utf-8')       # Kodi is opened again: nothing is refused now
        self.kodi.props.clear()
        self.kodi.load()
        self.kodi.wizard_starts()
        self.assertEqual(self.kodi.look(), [True])
        self.assertEqual(self.mine()['Night5'], ('bool', 'true'))
        self.kodi.look(5)
        self.assertEqual(self.kodi.told.count('ReloadSkin()'), 1)
        self.assertEqual(sorted(p.name for p in self.copy.parent.iterdir()), [self.copy.name])

    def twice(self):
        self.kodi.refuse()
        self.kodi.look(5)
        self.kodi.refuse({'Starts': ('string', '2')})
        self.kodi.look(3)
        self.assertTrue(self.again.is_file())

    def next_start(self):
        self.kodi.log.write_text('started\n', encoding='utf-8')
        self.kodi.props.clear()
        self.kodi.load()
        self.kodi.wizard_starts()

    def test_what_was_set_after_the_second_time_is_kept(self):
        self.twice()
        self.kodi.do('Skin.SetBool(New)')
        self.kodi.do('Skin.SetString(Starts,"9")')
        self.next_start()
        self.assertEqual(self.kodi.look(), [True])
        self.assertEqual(self.mine()['Night5'], ('bool', 'true'))
        self.assertEqual((self.mine()['New'], self.mine()['Starts']), (('bool', 'true'), ('string', '9')))
        self.kodi.look(5)
        self.assertFalse(self.again.exists())

    def test_a_name_a_window_only_asked_for_is_nothing_the_viewer_set(self):
        self.twice()
        self.kodi.now.update({'Night5': ('bool', 'false'), 'POVILRow_movies_1_path': ('string', '')})
        self.kodi.do('Skin.SetBool(New)')
        self.next_start()
        self.assertEqual(self.kodi.look(), [True])
        self.kodi.look(5)
        for name in ('Night5', 'POVILRow_movies_1_path'):
            self.assertEqual(self.mine()[name], self.MINE[name])
        self.assertEqual(self.mine()['New'], ('bool', 'true'))
        self.assertIn(b'plugin.video.pov', self.copy.read_bytes())

    def test_whole_again_in_the_same_session_nothing_waits_and_a_reset_later_stays(self):
        whole = self.kodi.file.read_bytes()
        self.twice()
        self.kodi.file.write_bytes(whole)
        self.kodi.load()
        self.kodi.touch()
        self.kodi.look(2)
        self.assertFalse(self.again.exists())
        self.next_start()
        self.kodi.look(2)
        self.kodi.told.clear()
        self.kodi.now = {k: (t, 'false' if t == 'bool' else '') for k, (t, v) in self.kodi.now.items()}
        self.kodi.write()
        self.assertEqual(self.kodi.look(4), [False] * 4)
        self.assertEqual(self.kodi.told, ['Skin.SetBool(POVILKept)'])

    def test_while_it_waits_nothing_is_read(self):
        self.twice()
        with patch.object(self.kodi.keeper, 'refusals', side_effect=AssertionError('the log is read')), \
                patch.object(self.kodi.keeper, 'read', side_effect=AssertionError('read again')):
            self.kodi.look(5)

    def test_whoever_resets_the_skin_keeps_it_so(self):
        for refused_before in (False, True):
            with self.subTest(refused_before):
                self.setUp()
                if refused_before:
                    self.kodi.refuse()
                    self.kodi.look(4)
                self.kodi.told.clear()
                self.kodi.now = {k: (t, 'false' if t == 'bool' else '') for k, (t, v) in self.kodi.now.items()}
                self.kodi.write()
                self.assertEqual(self.kodi.look(4), [False] * 4)
                self.assertEqual(self.kodi.told, ['Skin.SetBool(POVILKept)'])

    def test_a_backup_that_was_restored_stays(self):
        self.kodi.now = {'Night5': ('bool', 'false')}
        self.kodi.write()
        self.kodi.look()
        self.assertEqual(self.mine(), {'Night5': ('bool', 'false')})
        self.kodi.look()
        whole = self.kodi.file.read_bytes()
        self.kodi.refuse()                                  # refused, and read whole at once by the next load
        self.kodi.file.write_bytes(whole)
        self.kodi.load()
        self.kodi.touch()
        self.kodi.look(2)
        self.kodi.now = {'Other': ('bool', 'true')}
        self.kodi.write()
        self.assertEqual(self.kodi.look(2), [False] * 2)
        self.assertEqual(self.mine(), {'Other': ('bool', 'true')})

    def test_a_childs_profile_stays_one(self):
        now = {'povilchild': ('POVILChild', 'bool', 'true')}
        self.assertEqual(list(self.kodi.keeper.commands({'povilchild': ('POVILChild', 'bool', 'false')}, now)), [])
        self.assertEqual(list(self.kodi.keeper.commands(now, {})), ['Skin.SetBool(POVILChild)'])

    def test_a_file_only_kodi_can_read_is_left_alone(self):
        self.kodi.file.write_bytes(self.kodi.file.read_bytes().replace(b'<settings>', b'<settings>\x01'))
        self.kodi.touch()
        self.kodi.look(20)
        self.assertEqual(self.kodi.told, [])
        self.assertNotIn(b'\x01', self.copy.read_bytes())

    def test_a_quiet_screen_costs_one_look_at_the_files_time(self):
        with patch.object(self.kodi.keeper, 'read', side_effect=AssertionError('read again')):
            self.kodi.look(5)
        self.assertEqual(self.kodi.told, [])

    def test_a_disk_without_room_for_the_copy_is_asked_once(self):
        self.kodi.do('Skin.SetBool(New)')
        with patch.object(self.kodi.keeper.os, 'fsync', side_effect=OSError('no room')) as tried:
            with self.assertRaises(OSError):                # (host_patch_watch.py writes it to the log)
                self.kodi.look()
            self.kodi.look(5)
        self.assertEqual(tried.call_count, 1)
        self.assertNotIn(b'New', self.copy.read_bytes())


if __name__ == '__main__':
    unittest.main()
