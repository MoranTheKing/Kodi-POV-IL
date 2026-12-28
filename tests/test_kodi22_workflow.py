"""The workflow that builds the Kodi 22 app: it may not touch what everybody else downloads."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / '.github/workflows/build-kodi22.yml').read_text('utf-8')


class Workflow(unittest.TestCase):
    def test_nobody_gets_it_by_mistake(self):
        self.assertIn('workflow_dispatch', TEXT)
        self.assertNotRegex(TEXT, r'(?m)^  (push|schedule|release|pull_request):')
        self.assertEqual(TEXT.count('gh release create'), 1)
        self.assertIn('--prerelease --latest=false', TEXT)         # .../releases/latest stays the Kodi 21 one
        self.assertIn("default: 'draft'", TEXT)
        self.assertNotRegex(TEXT, r'gh release (delete|edit|upload)|deploy-pages|latest_\w+_version')
        self.assertNotIn('uses:', TEXT)

    def test_an_app_of_its_own(self):
        package = re.search(r"PACKAGE_ID: '([^']+)'", TEXT).group(1)
        self.assertEqual(len(package), len('org.xbmc.kodi'))
        other = (ROOT / '.github/workflows/build-apk.yml').read_text('utf-8')
        self.assertNotIn(package, other)
        self.assertNotEqual(package, 'org.xbmc.kodi')

    def test_what_comes_from_outside_is_checked(self):
        self.assertEqual(len(re.findall(r"KODI_SHA256_(?:32|64|WINDOWS): '[0-9a-f]{64}'", TEXT)), 3)
        self.assertEqual(TEXT.count('mirrors.kodi.tv'), TEXT.count('sha256sum -c'))

    def test_every_build_tests_with_the_same_libraries(self):
        """Ubuntu's own Pillow is older: the first build of the app stopped at one test (27 Dec 2026)."""
        for name in ('build-kodi22.yml', 'build-apk.yml', 'build-and-release.yml'):
            text = (ROOT / '.github/workflows' / name).read_text('utf-8')
            self.assertEqual(text.count('-m unittest discover'), 1, name)
            self.assertIn('tests/requirements.txt', text.split('-m unittest discover')[0], name)

    def test_its_steps_fit_the_tools(self):
        for tool in re.findall(r'python3 src/(\S+\.py)', TEXT):
            self.assertTrue((ROOT / tool).is_file(), tool)
        for tool in ('build_inside.py', 'pack_apk.py'):
            asked = TEXT.split('src/tools/kodi22/' + tool, 1)[1].split('\n            python3', 1)[0].split('\n            zipalign', 1)[0]
            knows = (ROOT / 'tools/kodi22' / tool).read_text('utf-8')
            for option in re.findall(r'(?<= )--[a-z]+', asked):
                self.assertIn("'%s'" % option, knows, tool)
        for platform in re.findall(r'one \S+ \S+ (\S+) \d\dbit', TEXT) + ['windows']:
            self.assertIn("'%s'" % platform, (ROOT / 'tools/kodi22/build_inside.py').read_text('utf-8'))

    def test_the_scripts_go_in_compiled(self):
        self.assertIn('--python "$PYTHON_314"', TEXT)
        self.assertIn('/opt/hostedtoolcache/Python/3.14.', TEXT)


class WindowsInstaller(unittest.TestCase):
    RAW = (ROOT / 'tools/kodi22/windows.nsi').read_bytes()
    NSI = RAW.decode('utf-8-sig')
    CODE = re.sub(r'(?m)^\s*;.*$', '', NSI)

    def test_the_hebrew_reads_as_hebrew(self):
        self.assertTrue(self.RAW.startswith(b'\xef\xbb\xbf'))
        self.assertIn('Unicode true', self.CODE)
        for box in re.findall(r'MessageBox .*', self.CODE):
            self.assertRegex(box, r'\$\{BOX\} "[^"]*[א-ת]', box)
            self.assertIn('/SD ID', box, 'a silent installation would wait for ever')

    def test_no_administrator(self):
        self.assertIn('RequestExecutionLevel user', self.CODE)
        self.assertIn(r'$LOCALAPPDATA\Programs', self.CODE)
        self.assertNotIn('HKLM', self.CODE)
        # a folder closed to this user is taken as well: asked by its name, not by what is in it
        self.assertRegex(self.CODE, r'\$\{While\} \$\{FileExists\} "\$INSTDIR"\s')
        self.assertLess(self.CODE.index('WriteRegStr HKCU "${KEY}"'), self.CODE.index('SetOutPath'))

    def test_the_viewers_own_things_stay(self):
        install, remove = self.CODE.split('Section "Uninstall"')
        self.assertEqual(re.findall(r'RMDir /r "([^"]+)"', install), ['$INSTDIR\\' + n for n in ('addons', 'media', 'system', 'userdata', 'portable_data-new', 'portable_data-new')])
        # a copy gets its name only when it is whole
        self.assertRegex(install, r'robocopy\.exe" "\$Old" "\$INSTDIR\\portable_data-new"')
        self.assertEqual(install.count(r'Rename "$INSTDIR\portable_data-new" "$INSTDIR\portable_data"'), 1)
        self.assertIn(r'${IfNot} ${FileExists} "$INSTDIR\portable_data\userdata\*.*"', install)
        self.assertNotRegex(self.CODE, r'(RMDir|Delete|Rename)[^\n]*(\$Old|\$From|PROGRAMFILES)')   # the Kodi 21 build is only read
        self.assertRegex(remove, r'(?s)MB_DEFBUTTON2.*IDNO keep\s+RMDir /r "\$INSTDIR\\portable_data"\s+DeleteRegKey HKCU "\$\{KEY\}"\s+keep:')

    def test_nobodys_accounts_are_copied_unasked(self):
        question = re.search(r'(?s)(StrCpy \$Old "").*?MessageBox MB_YESNO[^\n]* /SD (\w+) (\w+) (\w+)\s+StrCpy \$Old \$From\s+(\w+):', self.CODE)
        self.assertEqual(question.groups()[1:], ('IDNO', 'IDNO', 'fresh', 'fresh'))
        self.assertLess(question.end(), self.CODE.index('robocopy.exe'))
        self.assertEqual(self.CODE.count('StrCpy $Old '), 2)

    def test_it_gets_what_it_asks_for(self):
        call = TEXT.split('makensis', 1)[1].split('windows.nsi')[0]
        given = set(re.findall(r'-D(\w+)=', call))
        used = set(re.findall(r'\$\{(TREE|REDIST|ICON|VERSION|FILE_VERSION|OUT)\}', self.CODE))
        self.assertEqual(given, used)
        self.assertIn('-Setup.exe', TEXT.split('gh release create')[1])


if __name__ == '__main__':
    unittest.main()
