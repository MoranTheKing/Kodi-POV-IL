"""The workflow that builds the Kodi 22 app: it may not touch what everybody else downloads."""
import ast
import re
import shutil
import subprocess
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / '.github/workflows/build-kodi22.yml').read_text('utf-8')
TRY = (ROOT / '.github/workflows/try-kodi22-windows.yml').read_text('utf-8')


class Workflow(unittest.TestCase):
    def test_nobody_gets_it_by_mistake(self):
        self.assertIn('workflow_dispatch', TEXT)
        self.assertNotRegex(TEXT, r'(?m)^  (push|schedule|release|pull_request):')
        self.assertEqual(re.findall(r'gh release create (\S+)', TEXT), ['"$TAG"', 'app22'])
        self.assertIn('gh release create "$TAG" --draft --prerelease --latest=false', TEXT)       # .../releases/latest stays the Kodi 21 one
        self.assertIn("default: 'draft'", TEXT)
        self.assertNotRegex(TEXT + TRY, r'gh release delete|deploy-pages|latest_\w+_version')
        self.assertEqual(re.findall(r'gh release upload (\S+)', TEXT + TRY), ['app22', 'app22'])          # (never into the release of the Kodi 21 app)
        self.assertEqual(len(re.findall(r'gh release create .*--prerelease --latest=false', TEXT)), 2)
        self.assertEqual(re.findall(r'uses: (.*)', TEXT + TRY), ['./.github/workflows/try-kodi22-windows.yml'])
        self.assertNotRegex(TRY, r'(?m)^  (push|schedule|release|pull_request):')
        self.assertNotRegex(TRY, r'gh release (create|edit)')

    def test_every_other_device_has_a_page_too(self):
        """LG, CoreELEC, Apple, Mac and Linux: Kodi's own 22 and the Wizard in it. The page is found from every page that offers the app."""
        page = (ROOT / 'downloads/kodi22/other/index.html').read_text('utf-8')
        for name, link in (('downloads/index.html', 'kodi22/other/'), ('downloads/kodi22/index.html', 'other/'), ('downloads/lg-tv/index.html', '../kodi22/other/'),
                           ('README.md', 'https://morantheking.github.io/Kodi-POV-IL/downloads/kodi22/other/')):
            text = (ROOT / name).read_text('utf-8')
            self.assertTrue('href="%s"' % link in text or '(%s)' % link in text, name)
        self.assertIn('https://morantheking.github.io/Kodi-POV-IL/wizard-new/', page)
        here = ROOT / 'downloads/kodi22/other'
        for link in re.findall(r'href="(\.\./[^"]*)"', page):
            place = (here / link).resolve()
            self.assertTrue(place.is_file() or (place / 'index.html').is_file(), link)

    def test_everybody_gets_it_only_after_it_was_tried(self):
        build, rest = TEXT.split('\n  try:\n')
        trial, publish = rest.split('\n  publish:\n')
        self.assertNotIn('--draft=false', build)
        self.assertNotRegex(build + trial, r'gh release upload|release create app22')
        self.assertIn('needs: build', trial)
        self.assertIn('needs: [build, try]', publish)
        self.assertIn("if: github.event.inputs.publish == 'prerelease'", publish)
        self.assertEqual(re.findall(r'gh release edit .*?(--draft.*)', TEXT), ['--draft=false --prerelease --latest=false'])
        # first the question whether a newer app is out, then the three files, and only then does anybody see anything
        steps = [publish.index(one) for one in ('if [ "${newest:-0}" -gt "$NUMBER" ]', 'gh release download', 'test -s ',
                                                'gh release edit', 'gh release create', 'gh release upload')]
        self.assertEqual(steps, sorted(steps))
        self.assertRegex(publish, r'(?m)^    concurrency: ')

    def test_which_app_is_the_newest(self):
        """The very lines of the workflow, given the names that GitHub would give."""
        shell = shutil.which('bash')
        if not shell or 'system32' in shell.lower():
            self.skipTest('no bash here')
        lines = re.search(r'(?s)( +newest="\$\(gh api .*?\n +fi\n)', TEXT)[1]
        for tags, number, stops in (('v21.3-povil.57 addons-latest', 7, False), ('v22.0-povil.6 v22.0-povil.7 app22', 7, False),
                                    ('v22.0-povil.10 v22.0-povil.9 v21.3-povil.57', 9, True), ('', 1, False),
                                    ('v22.0-povil.8 v22.0-povil.80-old xv22.0-povil.99', 8, False)):
            script = 'set -euo pipefail\ngh() { printf "%s\\n" ' + (tags or '""') + '; }\nREPO=a/b\nNUMBER=' + str(number) + '\n' + lines
            ran = subprocess.run([shell, '-c', script], capture_output=True, text=True, errors='replace')
            self.assertEqual((ran.returncode, 'is newer' in ran.stdout), (1, True) if stops else (0, False), (tags, ran.stderr))

    def test_the_page_leads_to_the_files_that_are_put_there(self):
        put = re.search(r'gh release upload app22 .*--clobber (.*)', TEXT)[1].split()
        self.assertEqual(put, ['Kodi-POV-IL-22-' + one for one in re.search(r'for one in (.*); do', TEXT)[1].split()])
        page = (ROOT / 'downloads/kodi22/index.html').read_text('utf-8')
        there = 'github.com/MoranTheKing/Kodi-POV-IL/releases/download/app22/'
        self.assertEqual(sorted(re.findall(r'href="https://' + re.escape(there) + r'([^"]+)"', page)), sorted(put))
        self.assertEqual(re.findall(r'<code>' + re.escape(there) + r'([^<]+)</code>', page), [put[0]])         # what is typed by hand on a television
        self.assertIn('downloads/kodi22/', (ROOT / '22/index.html').read_text('utf-8'))
        self.assertIn('/downloads/kodi22/', TEXT)

    def test_the_site_leads_to_the_page(self):
        for name in ('downloads/index.html', 'install.html', 'index.html', 'README.md'):
            text = (ROOT / name).read_text('utf-8')
            self.assertIn('downloads/kodi22/' if name != 'downloads/index.html' else 'href="kodi22/"', text, name)
            self.assertNotIn('releases/download/v22', text, name)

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
        boxes = re.findall(r'MessageBox .*', self.CODE)
        self.assertEqual(len(boxes), 9)
        for box in boxes:
            self.assertRegex(box, r'^MessageBox [A-Z0-9_|]+ "[^"]*[א-ת]', box)
            self.assertIn('/SD ID', box, 'a silent installation would wait for ever')
        # NSIS turns the boxes of a Hebrew installer around by itself: with these two as well they were left to right (28 Dec 2026)
        self.assertNotRegex(self.CODE, r'MB_RTLREADING|MB_RIGHT')
        self.assertIn('MUI_LANGUAGE "Hebrew"', self.CODE)

    @unittest.skipUnless(shutil.which('makensis'), 'only the machine that builds it has NSIS')
    def test_it_compiles(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as room:
            room = Path(room)
            (room / 'tree/system').mkdir(parents=True)
            (room / 'tree/system/povil-inside.json').write_text('{}')
            (room / 'redist.exe').write_bytes(b'x')
            Image.new('RGBA', (32, 32)).save(room / 'povil.ico')
            done = subprocess.run(['makensis', '-V2', '-INPUTCHARSET', 'UTF8', '-DTREE=%s' % (room / 'tree'), '-DREDIST=%s' % (room / 'redist.exe'),
                                   '-DICON=%s' % (room / 'povil.ico'), '-DVERSION=22.0-povil.1', '-DFILE_VERSION=22.0.0.1', '-DOUT=%s' % (room / 'out.exe'),
                                   str(ROOT / 'tools/kodi22/windows.nsi')], capture_output=True, text=True, errors='replace')
            self.assertEqual((done.returncode, 'warning' in done.stdout.lower()), (0, False), done.stdout[-3000:] + done.stderr[-1000:])

    def test_no_administrator(self):
        self.assertIn('RequestExecutionLevel user', self.CODE)
        self.assertIn(r'$LOCALAPPDATA\Programs', self.CODE)
        self.assertEqual(re.findall(r'(\w+) [^\n]*HKLM', self.CODE), ['ReadRegStr'])
        # a folder closed to this user is taken as well: asked by its name, not by what is in it
        self.assertRegex(self.CODE, r'\$\{While\} \$\{FileExists\} "\$INSTDIR"\s')
        self.assertLess(self.CODE.index('WriteRegStr HKCU "${KEY}"'), self.CODE.index('SetOutPath'))

    def test_the_viewers_own_things_stay(self):
        install, remove = self.CODE.split('Section "Uninstall"')
        self.assertEqual(re.findall(r'RMDir /r "([^"]+)"', install), ['$INSTDIR\\' + n for n in (
            'addons', 'media', 'system', 'userdata', 'portable_data-new', 'portable_data-new\\addons\\$2', 'portable_data-new')])
        # a copy gets its name only when it is whole
        self.assertRegex(install, r'robocopy\.exe" "\$Old" "\$INSTDIR\\portable_data-new"')
        self.assertEqual(install.count(r'Rename "$INSTDIR\portable_data-new" "$INSTDIR\portable_data"'), 1)
        self.assertIn(r'${IfNot} ${FileExists} "$INSTDIR\portable_data\userdata\*.*"', install)
        self.assertNotRegex(self.CODE, r'(RMDir|Delete|Rename)[^\n]*(\$Old|\$From|PROGRAMFILES)')   # the Kodi 21 build is only read
        self.assertRegex(remove, r'(?s)MB_DEFBUTTON2.*IDNO keep\s+(!insertmacro SAY [^\n]*\s+)?RMDir /r "\$INSTDIR\\portable_data"\s+DeleteRegKey HKCU "\$\{KEY\}"\s+keep:')

    def test_nobodys_accounts_are_copied_unasked(self):
        asks = re.search(r'(?s)StrCpy \$Old "".*?\$\{DoWhile\}(.*?)\$\{Loop\}', self.CODE)
        self.assertEqual(re.findall(r'MessageBox MB_YESNO[^\n]* /SD (\w+) (\w+) (\w+)', asks[1]), [('IDNO', 'IDNO', 'another')] * 2)
        self.assertRegex(asks[1], r'\$\{EndIf\}\s+StrCpy \$Old \$From\s+\$\{ExitDo\}\s+another:')
        self.assertLess(asks.end(), self.CODE.index('robocopy.exe'))
        self.assertEqual(self.CODE.count('StrCpy $Old '), 2)

    def test_the_build_in_an_ordinary_kodi_is_found_too(self):
        """It looked only where our own installer puts a build (review of 29 Dec 2026). An ordinary Kodi without the build is nobody's business."""
        place = re.search(r'(?s)!macro OR_THE_BUILD_IN FOLDER MARK\n(.*?)!macroend', self.CODE.replace('\r', ''))[1]
        self.assertEqual(re.findall(r'(\$\{\w+\}) \$\{FileExists\} "([^"]+)"', place), [
            ('${If}', r'${FOLDER}\userdata\guisettings.xml'), ('${AndIf}', r'${FOLDER}\userdata\${MARK}')])
        self.assertIn('!define WHOLE "kodipovil.provisioned"', self.CODE)
        self.assertEqual(re.findall(r'!insertmacro OR_THE_BUILD_IN "([^"]+)" "([^"]+)"', self.CODE), [
            (r'$PROGRAMFILES64\Kodi POV IL\portable_data', 'guisettings.xml'), (r'$9\portable_data', '${WHOLE}'), (r'$APPDATA\Kodi', '${WHOLE}'),
            (r'${STORE}\LocalCache\Roaming\Kodi', '${WHOLE}'), (r'${STORE}\LocalState', '${WHOLE}')])

    def test_the_one_that_was_closed_last_is_asked_about_first(self):
        """Two old builds on one computer: the first in a fixed row had nobody's accounts in it (a viewer, 1 Jan 2027)."""
        place = re.search(r'(?s)!macro OR_THE_BUILD_IN FOLDER MARK\n(.*?)!macroend', self.CODE.replace('\r', ''))[1]
        self.assertIn('StrCpy $7 "$2$1$0$4$5$6"', place)            # (year, month, day, hours, minutes, seconds: GetTime gives the day first)
        self.assertRegex(place, r'\$\{If\} \$7 S< \$Before\s+\$\{AndIf\} \$7 S> \$Closed\s+StrCpy \$Closed \$7\s+StrCpy \$From')

    def test_what_kodi_makes_again_does_not_come(self):
        copy = re.search(r'robocopy\.exe"[^\n]*', self.CODE)[0]
        folders, names = copy.split('/XD')[1].split('/XF')
        self.assertEqual(re.findall(r'"\$Old\\([^"]+)"', folders), ['temp', 'cache', r'addons\temp', r'addons\packages', r'userdata\Thumbnails', 'My_Builds'])
        self.assertEqual(names.strip(" \r'").split(), ['kodi.log', 'kodi.old.log', 'kodi_stacktrace*.txt', 'kodi_crashlog*.dmp'])

    def test_a_closing_kodi_is_waited_for(self):
        wait = re.search(r'(?s)Function \$\{UN\}WaitUntilClosed(.*?)FunctionEnd', self.CODE)[1]
        self.assertRegex(wait, r'(?s)StrCpy \$3 0\s+again:.*IfErrors closed\s+\$\{If\} \$3 < 40 .*IntOp \$3 \$3 \+ 1\s+Sleep 1000\s+Goto again\s+\$\{EndIf\}\s+MessageBox')

    def test_the_trial_knows_this_installer(self):
        """try_setup.py looks for what windows.nsi writes; what it cannot find it would take for a fault."""
        tree = ast.parse((ROOT / 'tools/kodi22/try_setup.py').read_text('utf-8'))
        knows = {}
        for node in tree.body:
            if isinstance(node, ast.Assign):
                names, values = node.targets[0], node.value
                pairs = zip(names.elts, values.elts) if isinstance(names, ast.Tuple) else [(names, values)]
                knows.update({name.id: one.value for name, one in pairs if isinstance(one, ast.Constant)})
        defines = dict(re.findall(r'!define (\w+) "([^"]*)"', self.CODE))
        self.assertEqual((knows['APP'], knows['KEY'], knows['LISTED']), (defines['APP'], defines['KEY'], defines['UNKEY']))
        self.assertIn(r'$LOCALAPPDATA\Programs\${APP}', self.CODE)
        self.assertIn('"/OLD="', self.CODE)
        fetch, use = re.split(r'(?m)^      - name: Try it\n', TRY)
        self.assertIn('tools/kodi22/try_setup.py', fetch)
        self.assertIn('python -X utf8 try_setup.py', use)
        self.assertNotRegex(use, 'env:|secrets|TOKEN')          # (the whole app runs in that step, with everybody's add-ons)
        self.assertNotRegex(fetch.split('steps:')[0], 'env:|TOKEN')

    def test_only_a_window_of_povs_own_counts(self):
        """Apps 7 to 9 went out with a home full of films, and none of them could be opened (29 Dec 2026)."""
        tree = ast.parse((ROOT / 'tools/kodi22/try_setup.py').read_text('utf-8'))
        names = lambda n: {n.name} if isinstance(n, ast.FunctionDef) else {x.id for t in getattr(n, 'targets', ()) for x in ast.walk(t) if isinstance(x, ast.Name)}
        tree.body = [n for n in tree.body if names(n) & {'HOME', 'POV', 'home_again', 'a_window'}]
        for opens in (True, False):
            now, at, asked = [0.0], [13000], []          # (a note of the build lies over the home)

            def rpc(method, **given):
                asked.append(method)
                if method == 'Input.Back':
                    at[0] = 10000
                elif method == 'Addons.ExecuteAddon':
                    self.assertEqual(at, [10000], 'nothing lies over the home when it is asked')
                    at[0] = 'extras' if opens else 13001          # (the other: the note comes back)
                elif method == 'XBMC.GetInfoBooleans':
                    return {given['booleans'][0]: at[0] == 'extras'}

            scope = {'rpc': rpc, 'where': lambda: at[0], 'time': types.SimpleNamespace(time=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))}
            exec(compile(tree, 'try_setup.py', 'exec'), scope)
            self.assertIs(scope['a_window'](), opens)
            self.assertEqual((at[0], asked.count('Addons.ExecuteAddon')), (10000, 1) if opens else (13001, 3))

    def test_it_gets_what_it_asks_for(self):
        call = TEXT.split('makensis', 1)[1].split('windows.nsi')[0]
        given = set(re.findall(r'-D(\w+)=', call))
        used = set(re.findall(r'\$\{(TREE|REDIST|ICON|VERSION|FILE_VERSION|OUT)\}', self.CODE))
        self.assertEqual(given, used)
        self.assertIn('-Setup.exe', TEXT.split('gh release create')[1])


if __name__ == '__main__':
    unittest.main()
