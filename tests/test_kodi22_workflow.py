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
        self.assertEqual(len(re.findall(r"KODI_SHA256_\d\d: '[0-9a-f]{64}'", TEXT)), 2)
        self.assertIn('sha256sum -c', TEXT)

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
        for platform in re.findall(r'one \S+ \S+ (\S+) \d\dbit', TEXT):
            self.assertIn("'%s'" % platform, (ROOT / 'tools/kodi22/build_inside.py').read_text('utf-8'))

    def test_the_scripts_go_in_compiled(self):
        self.assertIn('--python "$PYTHON_314"', TEXT)
        self.assertIn('/opt/hostedtoolcache/Python/3.14.', TEXT)


if __name__ == '__main__':
    unittest.main()
