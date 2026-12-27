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
    """A skin's settings the way Kodi keeps them: in memory, written over the file."""
    def __init__(self, root):
        self.root, self.props, self.told, self.busy = Path(root), {}, [], False
        self.file = self.root / 'addon_data' / SKIN / 'settings.xml'
        self.file.parent.mkdir(parents=True)
        self.log = self.root / 'kodi.log'
        self.log.write_text('started\n', encoding='utf-8')
        self.now, self.stamp = {}, 1000
        window = types.SimpleNamespace(getProperty=lambda k: self.props.get(k, ''), setProperty=self.props.__setitem__)
        self.modules = {
            'xbmc': types.SimpleNamespace(getSkinDir=lambda: SKIN, executebuiltin=self.do, log=lambda *a: None, LOGWARNING=2, getCondVisibility=lambda q: self.busy),
            'xbmcgui': types.SimpleNamespace(Window=lambda n: window),
            'xbmcvfs': types.SimpleNamespace(translatePath=lambda p: str(self.root / p.replace('special://profile/', '').replace('special://logpath/', '')))}
        with patch.dict(sys.modules, self.modules):
            spec = importlib.util.spec_from_file_location('skin_keeper_under_test', FILE)
            self.keeper = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.keeper)

    def write(self):
        root = ET.Element('settings')
        for name, (kind, value) in self.now.items():
            ET.SubElement(root, 'setting', id=name, type=kind).text = value
        ET.ElementTree(root).write(self.file, encoding='utf-8')
        self.touch()

    def touch(self):
        self.stamp += 10
        os.utime(self.file, (self.stamp, self.stamp))

    def do(self, command, wait=False):
        self.told.append(command)
        if command.startswith('Skin.SetBool('):
            self.now[command[13:-1]] = ('bool', 'true')
        elif command.startswith('Skin.SetString('):
            name, value = command[15:-1].split(',', 1)
            self.now[name] = ('string', value[1:-1].replace('\\"', '"').replace('\\\\', '\\'))
        elif command.startswith('Skin.Reset('):
            self.now[command[11:-1]] = (self.now[command[11:-1]][0], 'false' if self.now[command[11:-1]][0] == 'bool' else '')
        else:
            return
        self.write()

    def refuse(self, then):
        """The skin was loaded while its file was cut: Kodi says so, and goes on with nothing but what is set afterwards."""
        with open(self.log, 'a', encoding='utf-8') as log:
            log.write('error <general>: CAddon[%s]: failed to load addon settings from special://profile/addon_data/%s/settings.xml\n' % (SKIN, SKIN))
        self.now = dict(then)
        self.write()


class SkinKeeper(unittest.TestCase):
    MINE = {'POVILRow_movies_1_path': ('string', 'plugin://plugin.video.pov/?mode=a&name=x, "y" (z)\\'), 'Night5': ('bool', 'true'), 'Quiet': ('bool', 'false'), 'Gone': ('string', '')}

    def setUp(self):
        raw = tempfile.TemporaryDirectory()
        self.addCleanup(raw.cleanup)
        self.kodi = Kodi(raw.name)
        self.kodi.now = dict(self.MINE)
        self.kodi.write()
        for _ in range(2):
            self.assertFalse(self.kodi.keeper.look())       # marked, and then copied
        self.copy = self.kodi.root / 'addon_data/plugin.program.kodipovilwizard/skin_settings' / (SKIN + '.xml')
        self.assertEqual(self.copy.read_bytes(), self.kodi.file.read_bytes())
        self.kodi.told.clear()

    def mine(self):
        return {k: v for k, v in self.kodi.now.items() if k != 'POVILKept'}

    def test_it_all_comes_back_and_the_skin_is_drawn_anew_once(self):
        self.kodi.refuse({'Starts': ('string', '1'), 'Quiet': ('bool', 'true'), 'Gone': ('string', 'the default')})
        self.assertTrue(self.kodi.keeper.look())
        self.assertEqual(self.mine(), dict(self.MINE, Starts=('string', '1')))
        self.assertNotIn('ReloadSkin()', self.kodi.told)    # not in the half second in which Kodi writes it
        self.kodi.busy = True
        self.kodi.keeper.look()
        self.assertNotIn('ReloadSkin()', self.kodi.told)
        self.kodi.busy = False
        for _ in range(3):
            self.kodi.keeper.look()
        self.assertEqual(self.kodi.told.count('ReloadSkin()'), 1)

    def test_a_file_that_stays_cut_is_put_right_at_the_second_look(self):
        self.kodi.refuse({})
        self.kodi.file.write_bytes(b'<settings>\n    <setting id="Nig')
        self.kodi.touch()
        self.assertFalse(self.kodi.keeper.look())
        self.assertTrue(self.copy.is_file())
        self.assertTrue(self.kodi.keeper.look())
        self.assertEqual(self.mine(), {k: v for k, v in self.MINE.items() if v[1] not in ('', 'false')})

    def test_whoever_resets_the_skin_keeps_it_so(self):
        self.kodi.now = {k: (t, 'false' if t == 'bool' else '') for k, (t, v) in self.kodi.now.items()}
        self.kodi.write()
        for _ in range(3):
            self.assertFalse(self.kodi.keeper.look())
        self.assertEqual(self.kodi.told, ['Skin.SetBool(POVILKept)'])

    def test_a_backup_that_was_restored_stays_and_so_does_one_after_an_old_refusal(self):
        self.kodi.now = {'Night5': ('bool', 'false')}
        self.kodi.write()
        self.kodi.keeper.look()
        self.assertEqual(self.mine(), {'Night5': ('bool', 'false')})
        self.kodi.keeper.look()
        self.kodi.refuse({})
        self.kodi.keeper.look()
        self.kodi.keeper.look()
        self.kodi.now = {'Other': ('bool', 'true')}
        self.kodi.write()
        self.assertFalse(self.kodi.keeper.look())           # that refusal was dealt with
        self.assertEqual(self.mine(), {'Other': ('bool', 'true')})

    def test_a_quiet_screen_costs_one_look_at_the_files_time(self):
        with patch.object(self.kodi.keeper, 'read', side_effect=AssertionError('read again')):
            for _ in range(5):
                self.assertFalse(self.kodi.keeper.look())
        self.assertEqual(self.kodi.told, [])


if __name__ == '__main__':
    unittest.main()
