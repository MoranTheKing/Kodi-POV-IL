"""dist/Kodi-POV-IL-Umbrella-pack.zip: what whoever adds Umbrella from the build's menu begins with.

From then on the add-ons follow their developers, but in the Kodi 22 app the first update of CocoScrapers takes days
(lab, 30 Dec 2026: the third day). The pack had stood since August with CocoScrapers 1.0.39, which still asked EZTV, a
site that had been broken into and gave out Windows malware."""
import hashlib
import importlib.util
import io
import re
import subprocess
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('build_umbrella_pack', ROOT / 'tools/build_umbrella_pack.py')
TOOL = importlib.util.module_from_spec(spec)
spec.loader.exec_module(TOOL)
UMBRELLA, COCO = 'plugin.video.umbrella', 'script.module.cocoscrapers'
FOUR = {UMBRELLA, COCO, 'repository.umbrella', 'repository.cocoscrapers'}


def the_pack():
    """Before the tests GitHub empties dist/ of its copy; the commit still holds the pack."""
    if TOOL.PACK.is_file():
        return TOOL.PACK.read_bytes()
    return subprocess.run(['git', 'cat-file', 'blob', 'HEAD:dist/' + TOOL.PACK.name], cwd=str(ROOT),
                          check=True, stdout=subprocess.PIPE).stdout


class ThePack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pack = zipfile.ZipFile(io.BytesIO(the_pack()))
        cls.names = [item.filename for item in cls.pack.infolist() if not item.is_dir()]

    @classmethod
    def tearDownClass(cls):
        cls.pack.close()

    def version(self, ident):
        said = TOOL.about(self.pack.read('addons/%s/addon.xml' % ident))
        self.assertEqual(said[0], ident)        # Kodi passes over a folder that is not named as its add-on
        return TOOL.key(said[1])

    def test_four_add_ons_and_nothing_beside_them(self):
        self.assertIsNone(self.pack.testzip())
        self.assertEqual({tuple(name.split('/')[:2]) for name in self.names}, {('addons', ident) for ident in FOUR})
        self.assertEqual(len({name.lower() for name in self.names}), len(self.names))
        for name in self.names:
            self.assertNotRegex(name, r'\\|:|//|(^|/)\.\.?(/|$)')
        for ident in FOUR:
            self.version(ident)

    def test_umbrella_is_what_the_wizard_takes_for_up_to_date(self):
        # An older one would be fetched again at every press of the menu's line.
        wizard = (ROOT / 'plugin.program.kodipovilwizard/resources/libs/wizard.py').read_text('utf8')
        wanted, = re.findall(r"^UMBRELLA_PACK_VERSION = '([^']+)'", wizard, re.M)
        self.assertGreaterEqual(self.version(UMBRELLA), TOOL.key(wanted))

    def test_the_scraper_no_longer_asks_eztv(self):
        self.assertGreaterEqual(self.version(COCO), (1, 0, 46))
        self.assertEqual([name for name in self.names if 'eztv' in name.lower()], [])


def package(ident, version, files=()):
    """A developer's own zip: the add-on's folder at its top."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as archive:
        archive.writestr(ident + '/', '')
        archive.writestr(ident + '/addon.xml', '<?xml version="1.0"?>\n<addon id="%s" version="%s"/>' % (ident, version))
        for name, text in files:
            archive.writestr(ident + '/' + name, text)
    return out.getvalue()


class TheTool(unittest.TestCase):
    def setUp(self):
        self.umbrella = package(UMBRELLA, '2.0', [('a.py', 'new')])
        self.coco = package(COCO, '1.1', [('b.py', 'new too')])
        self.pin = {'version': '2.0', 'sha256': hashlib.sha256(self.umbrella).hexdigest()}
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w') as archive:
            for ident, version in ((UMBRELLA, '1.0'), (COCO, '1.0'), ('repository.umbrella', '3.0'),
                                   ('repository.cocoscrapers', '4.0')):
                archive.writestr('addons/%s/addon.xml' % ident, '<addon id="%s" version="%s"/>' % (ident, version))
                archive.writestr('addons/%s/old.txt' % ident, ident)
        self.present = out.getvalue()

    def make(self, umbrella=None, coco=None, pin=None, repository=None):
        return TOOL.make(umbrella or self.umbrella, coco or self.coco, self.present, pin or self.pin, repository)

    def test_the_developers_files_and_the_same_file_every_time(self):
        pack, versions = self.make()
        self.assertEqual(versions, {UMBRELLA: '2.0', COCO: '1.1', 'repository.umbrella': '3.0',
                                    'repository.cocoscrapers': '4.0'})
        self.assertEqual(pack, self.make()[0])
        with zipfile.ZipFile(io.BytesIO(pack)) as made:
            self.assertEqual({name: made.read(name) for name in made.namelist() if not name.endswith('addon.xml')},
                             {'addons/%s/a.py' % UMBRELLA: b'new', 'addons/%s/b.py' % COCO: b'new too',
                              'addons/repository.umbrella/old.txt': b'repository.umbrella',
                              'addons/repository.cocoscrapers/old.txt': b'repository.cocoscrapers'})

    def test_a_newer_page_of_the_repository(self):
        newer = b'<addon id="repository.umbrella" version="3.1"/>'
        pack, versions = self.make(repository=newer)
        self.assertEqual(versions['repository.umbrella'], '3.1')
        with zipfile.ZipFile(io.BytesIO(pack)) as made:
            self.assertEqual(made.read('addons/repository.umbrella/addon.xml'), newer)

    def test_what_it_refuses(self):
        other = package(UMBRELLA, '2.1')
        for wrong, said in (
                ({'umbrella': other}, 'not the one of the pin'),
                ({'coco': package('script.module.other', '9.0')}, 'outside its folder'),
                ({'coco': package(COCO, '0.9')}, 'older than'),
                ({'coco': package(COCO, '1.1~beta')}, 'not a plain release'),
                ({'coco': package(COCO, '1.1', [('../x', '')])}, 'outside'),
                ({'coco': package(COCO, '1.1', [('ADDON.xml', '')])}, 'twice'),
                ({'repository': b'<addon id="repository.other" version="9.0"/>'}, 'not of repository.umbrella')):
            with self.subTest(said), self.assertRaisesRegex(ValueError, said):
                self.make(**wrong)


if __name__ == '__main__':
    unittest.main()
