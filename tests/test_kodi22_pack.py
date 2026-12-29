"""The Kodi 22 package: the texts Android shows before Kodi itself is there, and the scripts that go in compiled."""
import importlib.util
import os
import struct
import subprocess
import sys
import tempfile
import types
import unittest
import zipfile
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


class Manifest(unittest.TestCase):
    INTERNET, INSTALL = 'android.permission.INTERNET', 'android.permission.REQUEST_INSTALL_PACKAGES'

    def setUp(self):
        self.pack = load(TOOLS / 'pack_apk.py', 'pack_apk')

    def manifest(self, *rights):
        """A small one, as Android's own tools write it: <manifest versionCode versionName><uses-permission name/>...</manifest>."""
        texts = ['versionCode', 'versionName', 'name', '22.0', 'manifest', 'uses-permission'] + list(rights)
        NONE = 0xffffffff

        def element(name, *attributes):
            own = b''.join(struct.pack('<IIIHBBI', NONE, key, value if kind == 3 else NONE, 8, 0, kind, value) for key, kind, value in attributes)
            return struct.pack('<HHIIIIIHHHHHH', 0x0102, 16, 36 + len(own), 1, NONE, NONE, name, 20, 20, len(attributes), 0, 0, 0) + own

        def end(name):
            return struct.pack('<HHIIIII', 0x0103, 16, 24, 1, NONE, NONE, name)
        body = struct.pack('<HHI3I', 0x0180, 8, 20, self.pack.VERSION_CODE, self.pack.VERSION_NAME, 0x01010003)
        body += element(4, (0, 16, 7), (1, 3, 3)) + b''.join(element(5, (2, 3, 6 + n)) + end(5) for n in range(len(rights))) + end(4)
        pool = a_pool(texts)
        return struct.pack('<HHI', 3, 8, 8 + len(pool) + len(body)) + pool + body

    def read(self, data):
        """(versionCode, versionName, [the rights it asks for])"""
        self.assertEqual(struct.unpack_from('<HHI', data), (3, 8, len(data)))
        pool, at, open_, rights, version = self.pack.Pool(data, 8), 0, [], [], []
        rest = data[8 + pool.size:]
        while at < len(rest):
            kind, head, size = struct.unpack_from('<HHI', rest, at)
            if kind == 0x0102:
                open_.append(struct.unpack_from('<I', rest, at + 20)[0])
                count = struct.unpack_from('<H', rest, at + 28)[0]
                for one in (struct.unpack_from('<IIIHBBI', rest, at + 36 + 20 * n) for n in range(count)):
                    self.assertIn(one[2], (0xffffffff, one[6]), 'the text and the value say the same')
                    (rights if len(open_) > 1 else version).append(pool.text[one[6]] if one[5] == 3 else one[6])
            elif kind == 0x0103:
                self.assertEqual(open_.pop(), struct.unpack_from('<I', rest, at + 20)[0])
            at += size
        self.assertEqual((at, open_), (len(rest), []))
        return version[0], version[1], rights

    def test_the_app_may_hand_android_a_newer_one_of_itself(self):
        old = self.manifest('android.permission.BLUETOOTH', self.INTERNET, 'android.permission.RECORD_AUDIO')
        self.assertEqual(self.read(old), (7, '22.0', ['android.permission.BLUETOOTH', self.INTERNET, 'android.permission.RECORD_AUDIO']))
        new = self.pack.edit_manifest(old, 2200008, '22.0-povil.8')
        self.assertEqual(self.read(new), (2200008, '22.0-povil.8', ['android.permission.BLUETOOTH', self.INTERNET, self.INSTALL, 'android.permission.RECORD_AUDIO']))
        self.assertEqual(self.read(self.pack.edit_manifest(new, 2200009, 'x')), (2200009, 'x', self.read(new)[2]), 'asked for once')

    def test_a_manifest_that_looks_otherwise_is_refused(self):
        with self.assertRaises(ValueError):
            self.pack.edit_manifest(self.manifest('android.permission.BLUETOOTH'), 1, 'x')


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


class KodisAdvancedSettings(unittest.TestCase):
    """Kodi reads them once, when it starts. What the build writes into them while it runs came one start late in a new app:
    its first film ended with "הניגון נכשל", and a small device kept every picture at its full size."""

    def test_nothing_of_the_build_waits_for_the_second_start(self):
        build = load(TOOLS / 'build_inside.py', 'build_inside_for_advanced')
        wizard, subtitles = ROOT / 'plugin.program.kodipovilwizard/resources', ROOT / 'service.subtitles.kodipovilai/resources/lib'
        dress = load(wizard / 'libs/inside_dress.py', 'inside_dress_for_advanced')
        for platform, door, size, art in (('windows', None, '9999', 'not_32bit'), ('android-aarch64', '9022', '9999', 'not_32bit'),
                                          ('android-armv7', '9022', '720', 'already_optimized')):
            with self.subTest(platform), tempfile.TemporaryDirectory() as folder, zipfile.ZipFile(wizard / 'bootstrap/config.zip') as pack:
                path = Path(folder, 'advancedsettings.xml')
                build.advanced_settings(pack, path, ROOT, platform, dress)
                root = build.ET.parse(path).getroot()
                self.assertEqual([root.findtext(tag) for tag in ('jsonrpc/tcpport', 'imageres', 'playlisttimeout', 'network/curllowspeedtime')], [door, size, '0', '5'])
                mine = build.ET.fromstring(pack.read('advancedsettings.xml'))
                self.assertEqual({n.tag for n in mine} - {n.tag for n in root}, set(), "the build's own lines stay")
                self.assertEqual(root.findtext('network/disableipv6'), mine.findtext('network/disableipv6'))
                was = path.read_bytes()                                 # the build's writers, as they run in the app: nothing is left for them
                timeout = load(subtitles / 'kodi_playlist_timeout_patcher.py', 'playlist_timeout_for_advanced')
                self.assertEqual([load(wizard / 'libs/stream_reconnect.py', 'stream_reconnect_for_advanced').ensure(str(path)), timeout.ensure_patched(str(path), str(path)),
                                  load(subtitles / 'kodi_32bit_artwork.py', 'artwork_for_advanced').ensure_optimized(str(path), platform == 'android-armv7')],
                                 ['already_set', 'unchanged', art])
                self.assertEqual(path.read_bytes(), was)

    def test_a_pack_that_changed_is_noticed(self):
        build = load(TOOLS / 'build_inside.py', 'build_inside_for_advanced')
        dress = load(ROOT / 'plugin.program.kodipovilwizard/resources/libs/inside_dress.py', 'inside_dress_for_advanced')
        for text in (b'<advancedsettings', b'<advancedsettings>\n\t<playlisttimeout>20</playlisttimeout>\n</advancedsettings>\n'):
            with tempfile.TemporaryDirectory() as folder, self.assertRaises(SystemExit):
                build.advanced_settings(types.SimpleNamespace(read=lambda name: text), Path(folder, 'a.xml'), ROOT, 'android-armv7', dress)


class SubtitlesOnAMiBox(unittest.TestCase):
    """Kodi 22 draws none on that chip until two of its files are changed, and it reads them when it starts: a new app comes with them."""
    TEXT = b'void main()\n{\n  gl_Position = m_matrix * m_attrpos;\n  gl_Position.z = m_depth * gl_Position.w;\n}\n'

    def given(self, texts):
        build = load(TOOLS / 'build_inside.py', 'build_inside_for_mali')
        libs = ROOT / 'plugin.program.kodipovilwizard/resources/libs'
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        kodi, out = Path(folder.name, 'kodi'), Path(folder.name, 'out')
        (kodi / 'system/shaders/GLES/2.0').mkdir(parents=True)
        for name, text in texts.items():
            (kodi / 'system/shaders/GLES/2.0' / name).write_bytes(text)
        build.subtitles_on_every_box(kodi, out, libs)
        return {p.name: p.read_bytes() for p in (out / 'system/shaders/GLES/2.0').iterdir()}, load(libs / 'mali_subtitles.py', 'mali_for_the_app'), kodi, out

    def test_the_app_comes_with_it(self):
        there, mali, kodi, out = self.given({'gles_shader_simple.vert': self.TEXT, 'gles_shader_clip.vert': self.TEXT, 'gles_shader_other.vert': self.TEXT})
        self.assertEqual(sorted(there), ['gles_shader_clip.vert', 'gles_shader_simple.vert'])
        for text in there.values():
            self.assertIn(b'gl_Position.z = 0.99 * m_depth * gl_Position.w;', text)
        self.assertEqual(set(mali.fix(str(out)).values()), {'already'}, 'nothing changes in the first run, so nobody is asked to close Kodi')
        self.assertEqual((kodi / 'system/shaders/GLES/2.0/gles_shader_simple.vert').read_bytes(), self.TEXT)

    def test_a_kodi_that_draws_otherwise_is_looked_at(self):
        with self.assertRaises(SystemExit):
            self.given({'gles_shader_simple.vert': self.TEXT, 'gles_shader_clip.vert': self.TEXT.replace(b'm_depth', b'm_layer')})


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
