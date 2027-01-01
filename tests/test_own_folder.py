"""Windows: the app opens on its own folder, however it was started (own_folder.py)."""
import importlib.util
import json
import os
import struct
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LIBS = ROOT / 'plugin.program.kodipovilwizard/resources/libs'
EXE = 'C:\\Users\\Dana\\AppData\\Local\\Programs\\Kodi POV IL 22\\kodi.exe'


def a_shortcut(target=EXE, hands_on='', wide=True, name='Kodi', icon='C:\\x.ico', tail=b'\x05\0\0\0rest\0\0\0\0'):
    """[MS-SHLLINK]: the header, where it leads (as a list and as a path), its texts, and what Windows adds behind them."""
    flags = 1 | 2 | (4 if name else 0) | 8 | 16 | (32 if hands_on else 0) | (64 if icon else 0) | (128 if wide else 0)
    head = b'\x4c\0\0\0' + b'\x01\x14\x02\0\0\0\0\0\xc0\0\0\0\0\0\0F' + struct.pack('<I', flags) + b'\x20\0\0\0' + b'\0' * 48
    body = target.encode('ascii') + b'\0'
    data = head + struct.pack('<H', 6) + b'\x04\0ab\0\0' + struct.pack('<I', 4 + len(body)) + body

    def words(text):
        return struct.pack('<H', len(text)) + text.encode('utf-16-le' if wide else 'latin-1')
    for text in (name, '..\\kodi.exe', 'C:\\Users', hands_on, icon):
        data += words(text) if text else b''
    return data + tail


class Place(unittest.TestCase):
    def setUp(self):
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.room = Path(room.name)
        self.app, self.usual = self.room / 'app', self.room / 'Roaming/Kodi'
        for folder in (self.app / 'portable_data', self.usual):
            folder.mkdir(parents=True)
        self.home, self.inside, self.done = self.usual, True, []
        self.profile = 'userdata/'
        where = lambda path: path.replace('special://xbmc/', str(self.app) + os.sep).replace('special://home/', str(self.home) + os.sep).replace(
            'special://masterprofile/', str(self.home / 'userdata') + os.sep).replace('special://profile/', str(self.home / self.profile) + os.sep)
        xbmc = types.SimpleNamespace(LOGINFO=1, LOGWARNING=2, LOGERROR=3, log=lambda text, level=1: self.done.append(('log', text)),
                                     executebuiltin=lambda order: self.done.append(('kodi', order)), sleep=lambda ms: self.slept())
        self.slept = lambda: None
        place = types.SimpleNamespace(inside=lambda: self.inside)
        self.modules = {'xbmc': xbmc, 'xbmcvfs': types.SimpleNamespace(translatePath=where),
                        'xbmcgui': types.SimpleNamespace(Dialog=lambda: types.SimpleNamespace(ok=lambda *words: self.done.append(('says', words)))),
                        'resources': types.ModuleType('resources'), 'resources.libs': types.ModuleType('resources.libs'),
                        'resources.libs.patches': types.SimpleNamespace(povil_place=place)}
        with mock.patch.dict(sys.modules, self.modules):
            spec = importlib.util.spec_from_file_location('own_folder_tested', LIBS / 'own_folder.py')
            self.it = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.it)
        windows = types.SimpleNamespace(**{name: getattr(os, name) for name in dir(os) if not name.startswith('__')})
        windows.name, windows.environ = 'nt', {'PATH': 'p', 'PYTHONPATH': 'x', 'APPDATA': str(self.room / 'Roaming')}
        windows.kill = lambda pid, how: self.done.append(('ends', (pid, how)))
        self.os = mock.patch.object(self.it, 'os', windows).start()
        self.addCleanup(mock.patch.stopall)
        self.started = []

    def go(self, error=None, ends=None):
        def wait(seconds):
            if ends is None:
                raise subprocess.TimeoutExpired('kodi', seconds)
            return ends

        def start(command, **more):
            if error:
                raise error
            self.started.append((command, more))
            return types.SimpleNamespace(wait=wait)
        with mock.patch.dict(sys.modules, self.modules), mock.patch('subprocess.Popen', start):
            return self.it.go_home()

    def kinds(self):
        return [kind for kind, _ in self.done if kind != 'log']


class OwnFolder(Place):
    def test_on_another_folder_it_opens_anew_on_its_own(self):
        self.assertIs(self.go(), True)
        command, more = self.started[0]
        self.assertEqual(command, '"%s" -p' % os.path.join(str(self.app) + os.sep, 'kodi.exe'))
        self.assertEqual(more['env'], {'PATH': 'p', 'APPDATA': str(self.room / 'Roaming'), 'POVIL_OWN_FOLDER': '1'})
        self.assertTrue(more['close_fds'] and more['creationflags'] == 0x208)
        self.assertEqual(self.done[-1], ('ends', (os.getpid(), 15)), 'at once: a Kodi that closes would write its settings into that folder')
        self.assertEqual(self.kinds(), ['ends'])

    def test_where_it_belongs_nothing_happens(self):
        self.home = self.app / 'portable_data'
        self.assertIs(self.go(), False)
        self.home = self.app / 'elsewhere' / '..' / 'portable_data'       # (the same folder in other words)
        (self.app / 'elsewhere').mkdir()
        self.assertIs(self.go(), False)
        self.assertEqual((self.started, self.done), ([], []))

    def test_only_the_app_and_only_on_windows(self):
        self.inside = False
        self.assertIs(self.go(), False)
        self.inside, self.os.name = True, 'posix'
        self.assertIs(self.go(), False)
        self.assertEqual((self.started, self.done), ([], []))

    def test_it_never_goes_round_in_circles(self):
        self.os.environ['POVIL_OWN_FOLDER'] = '1'
        self.assertIs(self.go(), True, 'the rest of the build does not begin there')
        self.assertEqual((self.started, self.kinds()), ([], ['says', 'ends']))

    def test_where_windows_starts_nothing_somebody_is_told(self):
        for way in (dict(error=PermissionError(5, 'denied')), dict(ends=3221225781)):
            self.done.clear()
            self.assertIs(self.go(**way), True)
            self.assertEqual(self.kinds(), ['says', 'ends'], 'closed by hand it would write its settings there')

    def test_the_app_is_open_on_its_own_folder_already(self):
        """One Kodi at a time on a folder: the second one ends by itself, and there is nothing to tell."""
        self.assertIs(self.go(ends=0), True)
        self.assertEqual(self.kinds(), ['ends'])

    def an_old_build(self, folder='userdata', noted=None, build=True):
        """As Kodi 22 leaves the settings of a folder that it has only opened: what equals the app's own says so."""
        data = self.usual / folder
        (data / 'addon_data/plugin.program.kodipovilwizard').mkdir(parents=True)
        text = ('<settings version="4">\n    <setting id="lookandfeel.skin" default="true">skin.povil.onyx</setting>\n    <setting id="locale.language" default="true">resource.language.he_il</setting>\n'
                '    <setting id="subtitles.languages" default="true">Hebrew</setting>\n    <setting id="subtitles.fontsize">60</setting>\n    <setting id="subtitles.bordersize" default="true">41</setting>\n'
                '    <setting id="videoplayer.seeksteps" default="true">-30,-10,10,30</setting>\n    <setting id="subtitles.bgopacity" default="true">35</setting>\n'
                '    <setting id="addons.unknownsources" default="true">true</setting>\n    <setting id="screensaver.mode" default="true" />\n    <setting id="videoscreen.screen" default="true">0</setting>\n</settings>\n')
        (data / 'guisettings.xml').write_text(text, 'utf-8', newline='')
        if build:
            (self.usual / 'userdata/kodipovil.provisioned').write_text('1')
        if noted:
            (data / 'addon_data/plugin.program.kodipovilwizard/kodi21_settings.json').write_text(json.dumps(noted), 'utf-8')
        return data / 'guisettings.xml', text

    def test_the_settings_of_the_other_kodi_are_as_they_were(self):
        """GitHub's Windows, 1 Jan 2027: Kodi 22 writes them anew before any add-on runs, as version 4, which Kodi 21 refuses as a whole."""
        path, text = self.an_old_build(noted={'lookandfeel.skin': 'skin.fentastic', 'locale.language': 'resource.language.he_il', 'subtitles.languages': ['Hebrew', 'English'],
                                              'subtitles.fontsize': 52, 'subtitles.bordersize': 25, 'addons.unknownsources': False, 'screensaver.mode': 'a & b',
                                              'videoplayer.seeksteps': [-60, 60]})
        self.assertIs(self.go(), True)
        self.assertEqual(self.kinds(), ['ends'])
        new = text.replace('version="4"', 'version="2"').replace(' default="true">skin.povil.onyx', '>skin.fentastic').replace(' default="true">resource', '>resource').replace(' default="true">Hebrew', '>Hebrew|English')
        new = new.replace(' default="true">-30,-10,10,30', '>-60,60').replace(' default="true">41', '>25').replace(' default="true">true', '>false').replace('"screensaver.mode" default="true" />', '"screensaver.mode">a &amp; b</setting>')
        self.assertEqual(path.read_text('utf-8'), new, 'what the viewer has set otherwise stays, and so does what the build never chose')
        self.assertEqual(new.count('default='), 2, 'and a setting that Kodi 21 did not show could not be noted')

    def test_where_nothing_was_noted_the_choices_of_the_build_stay(self):
        path, text = self.an_old_build()
        self.go()
        self.assertEqual(path.read_text('utf-8').count('default='), 1)
        self.assertIn('<settings version="2">', path.read_text('utf-8'))
        self.assertIn('<setting id="lookandfeel.skin">skin.povil.onyx</setting>', path.read_text('utf-8'))

    def test_the_kodi_of_somebody_without_the_build_goes_back_to_its_own(self):
        """It never made those choices, and at the word "default" it takes its own. But Hebrew is there only because somebody brought it."""
        path, text = self.an_old_build(build=False)
        text = text.replace('version="4"', 'version="2"')
        self.go()
        self.assertEqual(path.read_text('utf-8'), text)
        (self.usual / 'addons/resource.language.he_il').mkdir(parents=True)
        self.go()
        self.assertEqual(path.read_text('utf-8'), text.replace('"locale.language" default="true"', '"locale.language"'))

    def test_another_profile_has_settings_of_its_own(self):
        first, _ = self.an_old_build()
        self.profile = 'userdata/profiles/Dana/'
        second, _ = self.an_old_build(self.profile, noted={'lookandfeel.skin': 'skin.estuary'})
        self.go()
        self.assertIn('>skin.povil.onyx<', first.read_text('utf-8'))
        self.assertIn('<setting id="lookandfeel.skin">skin.estuary</setting>', second.read_text('utf-8'))

    def test_kodi_may_be_writing_them(self):
        path, text = self.an_old_build()
        path.write_text(text[:200], 'utf-8', newline='')
        self.slept = lambda: path.write_text(text, 'utf-8', newline='')
        self.go()
        self.assertEqual(path.read_text('utf-8').count('default='), 1)
        path.write_text(text[:200], 'utf-8', newline='')
        self.slept = lambda: None
        self.done.clear()
        self.go()
        self.assertEqual((path.read_text('utf-8'), self.kinds()), (text[:200], ['ends']), 'and it ends all the same')
        path.unlink()
        self.done.clear()
        self.go()
        self.assertEqual(self.kinds(), ['ends'])

    def test_it_belongs_there_even_before_the_folder_is(self):
        (self.app / 'portable_data').rmdir()
        self.assertIs(self.go(), True)


class Shortcuts(Place):
    def test_what_it_lacks_comes_in_and_all_else_stays(self):
        for wide in (True, False):
            for name in ('Kodi', ''):
                for icon in ('C:\\x.ico', ''):
                    with self.subTest(wide=wide, name=name, icon=icon):
                        self.assertEqual(self.it.with_folder(a_shortcut(wide=wide, name=name, icon=icon)),
                                         a_shortcut(hands_on='-p', wide=wide, name=name, icon=icon))

    def test_what_it_hands_on_already_stays(self):
        self.assertEqual(self.it.with_folder(a_shortcut(hands_on='-fs')), a_shortcut(hands_on='-fs -p'))
        for words in ('-p', '-fs -p', '--portable'):
            self.assertIsNone(self.it.with_folder(a_shortcut(hands_on=words)), words)

    def test_what_is_no_shortcut_stays(self):
        whole = a_shortcut()
        for data in (b'', b'x' * 200, whole[:30], whole[:90], whole[:140]):
            self.assertIsNone(self.it.with_folder(data))

    def test_only_those_that_lead_to_this_app(self):
        pins = self.room / 'Roaming/Microsoft/Internet Explorer/Quick Launch/User Pinned/TaskBar'
        pins.mkdir(parents=True)
        wrong, right, other = a_shortcut(EXE.upper()), a_shortcut(hands_on='-p'), a_shortcut('C:\\Program Files\\Kodi\\kodi.exe')
        for name, data in (('Kodi.lnk', wrong), ('Kodi POV IL 22.lnk', right), ('Old.LNK', other), ('notes.txt', wrong)):
            (pins / name).write_bytes(data)
        self.assertEqual(self.it.mend([(str(pins.parents[1]), True)], EXE), 1)
        self.assertEqual([(pins / name).read_bytes() for name in ('Kodi.lnk', 'Kodi POV IL 22.lnk', 'Old.LNK', 'notes.txt')],
                         [a_shortcut(EXE.upper(), hands_on='-p'), right, other, wrong])
        self.assertEqual(self.it.mend([(str(pins.parents[1]), True)], EXE), 0)
        self.assertEqual(len(list(pins.iterdir())), 4)

    def test_the_desktop_is_looked_at_and_not_what_lies_in_its_folders(self):
        desk = self.room / 'Desktop'
        (desk / 'work').mkdir(parents=True)
        for folder in (desk, desk / 'work'):
            (folder / 'Kodi.lnk').write_bytes(a_shortcut())
        self.assertEqual(self.it.mend([(str(desk), False)], EXE), 1)
        self.assertEqual((desk / 'work/Kodi.lnk').read_bytes(), a_shortcut())

    def test_the_taskbar_is_among_the_places(self):
        places = list(self.it._places())
        self.assertIn((os.path.join(str(self.room / 'Roaming'), 'Microsoft', 'Internet Explorer', 'Quick Launch'), True), places)


class AtTheStart(unittest.TestCase):
    def test_before_anything_there_is_touched(self):
        text = (LIBS.parents[1] / 'startup.py').read_text('utf-8')
        self.assertLess(text.index('if own_folder.go_home():\n    raise SystemExit'), text.index('if not _the_row_goes_first():\n'))


if __name__ == '__main__':
    unittest.main()
