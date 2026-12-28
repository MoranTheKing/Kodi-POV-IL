"""The Kodi 22 app without what nobody needs: what goes out, what stays, what goes in compiled, and the lists of a new device."""
import importlib.util
import json
import marshal
import os
import re
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools/kodi22'
PATCHES = ROOT / 'plugin.program.kodipovilwizard/resources/libs/patches'


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(path.parent))
    return module


light = load(TOOLS / 'light.py', 'light')
first_lists = load(TOOLS / 'first_lists.py', 'first_lists')


class WhatGoesOut(unittest.TestCase):
    OUT = {
        'android': ('addons/service.xbmc.versioncheck/addon.xml', 'addons/peripheral.joystick/resources/language/resource.language.de_de/strings.po',
                    'addons/skin.estuary/language/resource.language.fr_fr/strings.po', 'addons/webinterface.default/lang/_strings/de.json',
                    'python3.14/lib/python3.14/tkinter/__init__.py', 'python3.14/lib/python3.14/site-packages/setuptools/command/build.py',
                    'python3.14/lib/python3.14/site-packages/Cryptodome/SelfTest/Cipher/test_AES.py', 'python3.14/lib/python3.14/site-packages/Cryptodome/Cipher/AES.pyi',
                    'python3.14/lib/python3.14/__pycache__/os.cpython-314.pyc', 'addons/script.module.pil/PIL/Image.py', 'system/shaders/guishader_default.hlsl',
                    'addons/peripheral.joystick/resources/buttonmaps/xml/xinput/a.xml'),
        'windows': ('addons/service.xbmc.versioncheck/addon.xml', 'system/Python/Lib/idlelib/run.py', 'system/Python/Lib/site-packages/pip/__init__.py',
                    'system/shaders/GLES/2.0/gles_shader.vert', 'addons/peripheral.joystick/resources/buttonmaps/xml/android/a.xml')}
    STAYS = {
        'android': ('addons/peripheral.joystick/resources/language/resource.language.he_il/strings.po', 'addons/peripheral.joystick/resources/language/resource.language.en_gb/strings.po',
                    'addons/skin.estuary/language/resource.language.ru_ru/strings.po', 'addons/webinterface.default/lang/_strings/en.json', 'addons/webinterface.default/index.html',
                    'python3.14/lib/python3.14/os.py', 'python3.14/lib/python3.14/_pyrepl/console.py', 'python3.14/lib/python3.14/site-packages/Cryptodome/Cipher/AES.py',
                    'addons/script.module.pil/lib/PIL/Image.py', 'system/shaders/GLES/2.0/gles_shader.vert',
                    'addons/peripheral.joystick/resources/buttonmaps/xml/android/a.xml', 'addons/metadata.themoviedb.org.python/python/scraper.py', 'LICENSE.md',
                    'addons/resource.language.he_il/resources/strings.po', 'system/keymaps/keyboard.xml', 'addons/plugin.video.pov/resources/lib/router.py'),
        'windows': ('system/Python/Lib/os.py', 'system/shaders/guishader_default.hlsl', 'addons/peripheral.joystick/resources/buttonmaps/xml/xinput/a.xml',
                    'addons/script.module.pil/PIL/Image.py', 'system/keyboardlayouts/hebrew.xml')}

    def test_by_name(self):
        for platform in ('android', 'windows'):
            for name in self.OUT[platform]:
                self.assertTrue(light.needless(name, platform), (platform, name))
            for name in self.STAYS[platform]:
                self.assertFalse(light.needless(name, platform), (platform, name))

    def test_an_addon_says_what_it_is_in_the_languages_of_the_build(self):
        text = '''<addon id="x" name="X" version="1.0.0">
  <extension point="xbmc.addon.metadata">
    <summary lang="en_GB">English</summary>
    <summary lang="he_IL">עברית</summary>
    <summary lang="de_DE">Deutsch</summary>
    <description lang="de_DE">nur
    Deutsch</description>
    <disclaimer lang="en_GB">as is</disclaimer>
    <disclaimer lang="pl_PL"/>
    <platform>all</platform>
  </extension>
</addon>
'''
        out = light.about(text.encode('utf8')).decode('utf8')
        self.assertIn('<summary lang="en_GB">English</summary>\n    <summary lang="he_IL">עברית</summary>\n    <description lang="de_DE">nur\n    Deutsch</description>\n', out)
        self.assertIn('as is', out)
        for gone in ('de_DE">Deutsch', 'pl_PL'):
            self.assertNotIn(gone, out)
        self.assertEqual(light.about(out.encode('utf8')).decode('utf8'), out)
        import xml.etree.ElementTree as ET
        self.assertEqual(ET.fromstring(out).get('version'), '1.0.0')

    def test_kodis_own_list_names_only_what_is_there(self):
        """An add-on that is named there without optional="true" and is missing: Kodi does not start."""
        text = '<addons>\r\n  <addon>skin.estuary</addon>\r\n  <addon optional="true">service.xbmc.versioncheck</addon>\r\n  <addon>service.xbmc.versioncheck</addon>\r\n  <addon>xbmc.gui</addon>\r\n</addons>'
        self.assertEqual(light.manifest(text), '<addons>\r\n  <addon>skin.estuary</addon>\r\n  <addon>xbmc.gui</addon>\r\n</addons>')

    def test_the_build_stops_when_something_needed_is_gone(self):
        for platform in ('android', 'windows'):
            names = list(light.NEEDED[platform] + light.ALWAYS)
            light.complete(names, platform)
            light.complete([n + 'c' if n.endswith('.py') else n for n in names], platform)      # (compiled alone)
            for gone in names:
                with self.assertRaises(SystemExit):
                    light.complete([n for n in names if n != gone], platform)

    def test_a_folder_gets_lighter_and_ours_is_laid_over_it(self):
        with tempfile.TemporaryDirectory() as d:
            kodi, inside = Path(d, 'kodi'), Path(d, 'inside')
            for name in ('system/Python/Lib/os.py', 'system/Python/Lib/json/__init__.py', 'system/Python/Lib/venv/__init__.py', 'addons/a/a.py', 'addons/a/addon.xml'):
                (kodi / name).parent.mkdir(parents=True, exist_ok=True)
                (kodi / name).write_text('kodi', encoding='utf8')
            (kodi / 'system/addon-manifest.xml').write_bytes(b'<addons>\n  <addon>service.xbmc.versioncheck</addon>\n  <addon>a</addon>\n</addons>\n')
            for name in ('system/Python/Lib/os.pyc', 'addons/a/a.py', 'addons/a/__pycache__/a.cpython-314.opt-1.pyc'):
                (inside / name).parent.mkdir(parents=True, exist_ok=True)
                (inside / name).write_text('ours', encoding='utf8')
            self.assertEqual(light.lighten(kodi, 'windows')[0], 1)
            light.lay(inside, kodi)
            left = {p.relative_to(kodi).as_posix(): p.read_text('utf8') for p in kodi.rglob('*') if p.is_file()}
            self.assertEqual(left, {'system/Python/Lib/os.pyc': 'ours', 'system/Python/Lib/json/__init__.py': 'kodi', 'addons/a/a.py': 'ours', 'addons/a/addon.xml': 'kodi',
                                    'addons/a/__pycache__/a.cpython-314.opt-1.pyc': 'ours', 'system/addon-manifest.xml': '<addons>\n  <addon>a</addon>\n</addons>\n'})
            self.assertFalse((kodi / 'system/Python/Lib/venv').exists())

    def test_the_workflow_makes_the_windows_app_the_same_way(self):
        text = (ROOT / '.github/workflows/build-kodi22.yml').read_text('utf-8')
        self.assertRegex(text, r'light\.py "\$work/tree" --platform windows --over "\$work/inside"')
        self.assertIn("'assets/python3.14/*'", text, "Python's own library is compiled too: it has to be unpacked")


class Compiled(unittest.TestCase):
    """compile_all.py wants the Python of Kodi 22; here the one that is at hand does it, to see what comes out."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name) / 'app'
        self.tool = Path(tmp.name) / 'compile_all.py'
        text = (TOOLS / 'compile_all.py').read_text('utf-8')
        self.assertEqual(text.count('(3, 14)'), 1)
        self.tool.write_text(text.replace('(3, 14)', '(%d, %d)' % sys.version_info[:2]), encoding='utf-8')
        for name, body in (('addons/one/addon.xml', '<addon id="one"><extension point="xbmc.service" library="service.py"/></addon>'), ('addons/one/service.py', 'x = 1\n'),
                           ('addons/one/lib/part.py', 'assert False\nx = 1\n'), ('addons/one/lib/old.py', 'print "two"\n')):
            (self.top / name).parent.mkdir(parents=True, exist_ok=True)
            (self.top / name).write_text(body, encoding='utf-8')

    def run_it(self, *args):
        done = subprocess.run([sys.executable, '-I', str(self.tool), *args], capture_output=True, text=True, cwd=self.top)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('compiled 1 scripts', done.stdout)
        self.assertIn('1 could not be', done.stdout)
        return {p.relative_to(self.top).as_posix() for p in self.top.rglob('*') if p.is_file()}

    def test_a_copy_beside_a_script_is_tied_to_its_words(self):
        """The hooks of the build, and updates, change scripts at the viewer's: a copy that is not compared would hide that."""
        files = self.run_it('addons')
        copy = 'addons/one/lib/__pycache__/part.%s.opt-1.pyc' % sys.implementation.cache_tag
        self.assertEqual(files, {'addons/one/addon.xml', 'addons/one/service.py', 'addons/one/lib/part.py', 'addons/one/lib/old.py', copy})
        data = (self.top / copy).read_bytes()
        self.assertEqual(int.from_bytes(data[4:8], 'little'), 3, 'by its hash, and compared each time')
        self.assertIn(b'special://xbmc/addons/one/lib/part.py', data)

    def test_a_library_that_nobody_changes_stays_compiled_alone(self):
        files = self.run_it('--alone', 'addons/one')
        self.assertEqual(files, {'addons/one/addon.xml', 'addons/one/service.py', 'addons/one/lib/part.pyc', 'addons/one/lib/old.py'})
        self.assertEqual(int.from_bytes((self.top / 'addons/one/lib/part.pyc').read_bytes()[4:8], 'little'), 1, 'by its hash, and there is nothing to compare it with')
        done = subprocess.run([sys.executable, '-O', '-c', 'import sys; sys.path.insert(0, "addons/one/lib"); import part; print(part.x)'], capture_output=True, text=True, cwd=self.top)
        self.assertEqual(done.stdout.strip(), '1', done.stderr)

    def test_nothing_that_the_wizard_changes_is_compiled_alone(self):
        text = (TOOLS / 'build_inside.py').read_text('utf-8')
        libraries = re.compile(re.search(r"LIBRARIES = re\.compile\(r'(.+)'\)", text)[1])
        import ast
        body = ast.parse((PATCHES / 'patches_config.py').read_text('utf-8'))
        config = next(ast.literal_eval(n.value) for n in body.body if isinstance(n, ast.Assign) and n.targets[0].id == 'PATCH_CONFIG')
        changed = {p['addon_id'] for p in config}
        self.assertGreater(len(changed), 4)
        self.assertEqual([i for i in sorted(changed) if libraries.match(i) and i != 'script.module.acctmgr'], [])
        self.assertIn('if LIBRARIES.match(i) and i not in OURS', text)


class NewDevice(unittest.TestCase):
    def test_the_lists_are_those_the_home_asks_for(self):
        pack = first_lists.read()
        with tempfile.TemporaryDirectory() as d:
            laid, _, _ = first_lists.lay(Path(d), ROOT / 'skin.povil.onyx')
            self.assertGreater(laid, 20)
            data = Path(d, first_lists.saved.BROUGHT_LISTS).read_bytes()
            magic = first_lists.saved.BROUGHT_MAGIC
            self.assertTrue(data.startswith(magic))
            size = int.from_bytes(data[len(magic):len(magic) + 4], 'little')
            index, body = marshal.loads(data[len(magic) + 4:len(magic) + 4 + size]), data[len(magic) + 4 + size:]
            self.assertIn(index['first'], index['lists'])
            for query, (at, long_) in index['lists'].items():
                self.assertEqual(marshal.loads(zlib.decompress(body[at:at + long_])), pack['lists'][query])
            chart = json.loads(Path(d, first_lists.saved.BROUGHT_CHART).read_text('utf-8'))
            self.assertEqual((len(chart['movie']), len(chart['tv']), chart['at']), (10, 10, 0))

    def test_nothing_of_the_device_they_were_taken_from(self):
        for query, one in first_lists.read()['lists'].items():
            for text in first_lists.strings(one):
                self.assertIsNone(first_lists.SECRET.search(text), query[:60])
                self.assertIsNone(first_lists.AN_ADDRESS.search(text), query[:60])

    def test_an_address_of_that_device_is_told_the_way_every_app_understands(self):
        for text in (r'D:\kodi\addons\plugin.video.pov\resources\media\a.png', '/data/data/x/files/apk/assets/addons/plugin.video.pov/resources/media/a.png'):
            self.assertEqual(first_lists.portable(text), 'special://xbmc/addons/plugin.video.pov/resources/media/a.png')
        self.assertEqual(first_lists.portable('https://image.tmdb.org/t/p/w500/a.jpg'), 'https://image.tmdb.org/t/p/w500/a.jpg')

    def test_the_skin_in_the_app_asks_at_once(self):
        """Skin.HasSetting(PovilApp) is a setting nobody ever has: only the app's builder turns it into "not greeted yet"."""
        text = (TOOLS / 'build_inside.py').read_text('utf-8')
        scope = {'Path': Path}
        body = text[text.index('def at_once(skin):'):]
        exec(body[:re.search(r'\n\n\n', body).start()], scope)
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'xml').mkdir()
            for name in ('Startup.xml', 'Home.xml'):
                (Path(d) / 'xml' / name).write_bytes(b'<window>[Skin.HasSetting(TopOwn_movie) | Skin.HasSetting(PovilApp)] Skin.HasSetting(Hello5)</window>')
            self.assertEqual(scope['at_once'](Path(d)), 2)
            for name in ('Startup.xml', 'Home.xml'):
                self.assertEqual((Path(d) / 'xml' / name).read_bytes(), b'<window>[Skin.HasSetting(TopOwn_movie) | !Skin.HasSetting(Hello5)] Skin.HasSetting(Hello5)</window>')
            self.assertEqual(scope['at_once'](Path(d)), 0)
        others = [p.name for p in (ROOT / 'skin.povil.onyx').rglob('*') if p.suffix in ('.xml', '.py') and p.name not in ('Startup.xml', 'Home.xml') and b'PovilApp' in p.read_bytes()]
        self.assertEqual(others, [], 'the builder looks for it in two files only')


if __name__ == '__main__':
    unittest.main()
