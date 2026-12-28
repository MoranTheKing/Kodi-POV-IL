"""The Kodi 22 package: the texts Android shows before Kodi itself is there, and the scripts that go in compiled."""
import importlib.util
import os
import struct
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools/kodi22'


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def a_pool(texts):
    """A pool as Android's own tools write it, UTF-8, each length in one byte."""
    raw = [bytes((len(t), len(t.encode('utf8')))) + t.encode('utf8') + b'\0' for t in texts]
    offsets, body = [], b''
    for r in raw:
        offsets.append(len(body))
        body += r
    body += b'\0' * (-len(body) % 4)
    start = 28 + 4 * len(raw)
    return struct.pack('<HHI5I', 1, 28, start + len(body), len(raw), 0, 0x100, start, 0) + struct.pack('<%dI' % len(raw), *offsets) + body


class Texts(unittest.TestCase):
    def setUp(self):
        self.pack = load(TOOLS / 'pack_apk.py', 'pack_apk')

    def test_a_long_hebrew_text_goes_in_whole(self):
        pool = self.pack.Pool(a_pool(['Continue', 'left', 'Info']), 0)
        long_ = 'שלום ' * 60
        pool.put(0, long_)
        pool.put(2, 'רגע')
        again = self.pack.Pool(pool.bytes(), 0)
        self.assertEqual(again.text, [long_, 'left', 'רגע'])
        self.assertEqual(again.raw[1], pool.raw[1])

    def test_lengths_android_reads(self):
        for n in (1, 63, 64, 127, 128, 16383):                      # (two bytes a letter: 64 of them are the first that need a long length)
            pool = self.pack.Pool(a_pool(['x']), 0)
            pool.put(0, 'א' * n)
            self.assertEqual(self.pack.Pool(pool.bytes(), 0).text, ['א' * n])
        with self.assertRaises(ValueError):
            pool.put(0, 'א' * 16384)

    def test_every_text_is_hebrew_and_says_what_the_english_one_did(self):
        for english, hebrew in self.pack.TEXTS.items():
            self.assertRegex(hebrew, '[א-ת]')
            self.assertNotRegex(hebrew, r'[A-Za-z%]', 'a name put in by Kodi would stand in the middle of a Hebrew sentence')
            self.assertLessEqual(len(hebrew.encode('utf8')), 0x7fff)
        self.assertEqual(self.pack.TEXTS['Continue'], 'המשך')


class Compiled(unittest.TestCase):
    def test_another_python_is_refused(self):
        if sys.version_info[:2] == (3, 14):
            self.skipTest('this is the right one')
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'a.py').write_text('x = 1\n')
            done = subprocess.run([sys.executable, '-I', str(TOOLS / 'compile_all.py'), d], capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('3.14', done.stderr)
            self.assertEqual(os.listdir(d), ['a.py'])


class KodisOwnDefaults(unittest.TestCase):
    """The build's choices stand where Kodi looks for its defaults: nothing has to be set, and "reset" keeps the build's look."""
    KODI = '''<settings><section id="s"><category id="c"><group id="1">
<setting id="general.addonupdates" type="integer" label="1"><level>2</level><default>0</default></setting>
<setting id="services.wsdiscovery" type="boolean" label="37048" help="37049"><level>2</level><default>true</default><control type="toggle" /></setting>
<setting id="services.webserver" type="boolean" label="2"><default>false</default></setting>
<setting id="lookandfeel.skin" type="addon" label="3"><default>skin.estuary</default></setting>
<setting id="videoplayer.seeksteps" type="list[integer]" label="4"><default>-600,-10,10,600</default></setting>
</group></category></section></settings>'''
    BUILD = '''<settings version="2"><setting id="lookandfeel.skin">skin.povil.onyx</setting><setting id="services.webserver">true</setting>
<setting id="videoplayer.seeksteps">-60|60</setting><setting id="not.known.here">1</setting></settings>'''

    def defaults(self, where):
        build = load(TOOLS / 'build_inside.py', 'build_inside_for_defaults')
        with tempfile.TemporaryDirectory() as folder:
            kodi, out = Path(folder, 'kodi'), Path(folder, 'out')
            (kodi / 'system/settings').mkdir(parents=True)
            (kodi / 'system/settings/settings.xml').write_text(self.KODI, 'utf-8')
            was = build.kodi_defaults(kodi, out, types.SimpleNamespace(read=lambda name: self.BUILD), where)
            settings = build.ET.parse(out / 'system/settings/settings.xml').getroot().iter('setting')
            return {s.get('id'): s.findtext('default') for s in settings}, was

    def test_windows_has_nothing_to_ask_about_its_firewall(self):
        windows, was = self.defaults('windows')
        android, _ = self.defaults('android')
        self.assertEqual(windows.pop('services.wsdiscovery'), 'false')
        self.assertEqual(android.pop('services.wsdiscovery'), 'true', 'a box looks for the folders of a computer')
        self.assertEqual(windows, android)
        self.assertEqual(windows, {'general.addonupdates': '2', 'services.webserver': 'false', 'lookandfeel.skin': 'skin.povil.onyx', 'videoplayer.seeksteps': '-60,60'})
        self.assertEqual(was, {'general.addonupdates': '0', 'services.wsdiscovery': 'true', 'lookandfeel.skin': 'skin.estuary', 'videoplayer.seeksteps': '-600,-10,10,600'})


class OnlyInside(unittest.TestCase):
    def test_a_hook_for_the_app_is_off_on_kodi_21(self):
        text = (ROOT / 'plugin.program.kodipovilwizard/resources/libs/patch_engine.py').read_text('utf-8')
        body = text[text.index("if entry.get('only_inside')"):]
        body = body[:body.index("addon_id = entry.get(")]
        import textwrap
        for inside, wanted, off in ((False, True, False), (True, True, True), (True, None, True)):
            scope = {'entry': {'only_inside': wanted}, 'is_enabled': True, '_place': lambda: types.SimpleNamespace(inside=lambda: inside)}
            exec(textwrap.dedent('            ' + body), scope)
            self.assertEqual(scope['is_enabled'], off, (inside, wanted))

    def test_the_subtitle_addon_leaves_the_updates_to_the_app(self):
        kodi_utils = types.SimpleNamespace(get_setting=lambda *a: '', set_setting=lambda *a: self.fail('nothing is to be set'), log=lambda *a, **k: None)
        lib = types.ModuleType('resources.lib')
        lib.kodi_utils = kodi_utils
        for inside in (True, False):
            with patch.dict(sys.modules, {'resources': types.ModuleType('resources'), 'resources.lib': lib, 'resources.lib.kodi_utils': kodi_utils,
                                          'xbmcvfs': types.SimpleNamespace(exists=lambda path: inside and path == 'special://xbmc/system/povil-inside.json')}):
                text = (ROOT / 'service.subtitles.kodipovilai/resources/lib/addon_autoupdate_repair.py').read_text('utf-8')
                body = text[text.index('def _app_looks_after_it'):]
                scope = {}
                exec(body[:body.index('\n\n\n')], scope)
                self.assertIs(scope['_app_looks_after_it'](), inside)


if __name__ == '__main__':
    unittest.main()
