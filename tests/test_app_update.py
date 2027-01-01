# -*- coding: utf-8 -*-
"""The Kodi 22 app brings its own next number (app_update.py in the Wizard, app_list.py in tools/kodi22)."""
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LIBS = ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'
WORKFLOW = (ROOT / '.github' / 'workflows' / 'build-kodi22.yml').read_text(encoding='utf-8')
BYTES = bytes(range(256)) * 4096                # a megabyte


def load(path, modules=None):
    spec = importlib.util.spec_from_file_location('under_test_' + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, modules or {}):
        spec.loader.exec_module(module)
    return module


app_list = load(ROOT / 'tools' / 'kodi22' / 'app_list.py')


class Answer(io.BytesIO):
    """What the server gives, and where it is cut."""
    def __init__(self, data, status=200, cut=None, error=None):
        super().__init__(data if cut is None else data[:cut])
        self.status, self.error = status, error

    def read1(self, count=-1):
        return self.read(count)

    def read(self, count=-1):
        piece = super().read(count)
        if not piece and self.error:
            raise self.error
        return piece


class Kodi:
    """A stand-in for the app on one device."""
    def __init__(self, test, number=12, android=True, front=True):
        self.folder = tempfile.mkdtemp()
        test.addCleanup(shutil.rmtree, self.folder, True)
        self.test, self.now, self.abort, self.child, self.platform = test, 1000.0, False, None, 'Android' if android else 'Windows'
        self.orders, self.asked, self.told, self.answers, self.lines, self.steps, self.waits = [], [], [], [], [], [], []
        self.calls, self.server, self.front, self.windows, self.free = [], {}, front, [], 10 ** 12
        self.opens = None
        self.listed = dict(number=13, since=13, line='קודי 22 הסופי כבר כאן.', files={
            kind: {'size': len(BYTES), 'sha256': hashlib.sha256(BYTES).hexdigest()} for kind in app_list.KINDS})
        kodi = self

        class Monitor:
            asked = False

            def waitForAbort(self, seconds):
                kodi.waits.append(seconds)
                kodi.now += seconds
                test.assertLess(len(kodi.waits), 5000, 'it waits for ever')
                return kodi.abort

            def abortRequested(self):
                return kodi.abort

        class Progress:
            def __init__(self, heading, text, stop=None):
                self.open, self.said = True, (heading, text, stop)
                kodi.windows.append(self)

            def __call__(self, done, of):
                kodi.steps.append((done, of))
                if kodi.stops and done >= kodi.stops:
                    raise kodi.moving.Stopped()

            def close(self):
                self.open = False

        class Dialog:
            def ok(self, heading, text):
                test.assertFalse([one for one in kodi.windows if one.open], 'a word under a window')
                kodi.told.append(text)

        def question(heading, text, no, yes, first_yes=True):
            kodi.asked.append(text)
            return kodi.answers.pop(0)
        self.stops, self.monitor = None, Monitor()
        self.moving = types.SimpleNamespace(Stopped=type('Stopped', (Exception,), {}))
        talk = types.SimpleNamespace(_Progress=Progress, _question=question, moving=self.moving, _KodiCloses=type('Closes', (Exception,), {}), _in_front=lambda: self.front)
        xbmc = types.SimpleNamespace(LOGINFO=1, LOGWARNING=2, LOGERROR=3, Monitor=Monitor, executebuiltin=self.order,
                                     getCondVisibility=lambda what: what == 'System.Platform.' + self.platform)
        place = types.SimpleNamespace(bundle=lambda: {'build': '22.0-povil.%d' % number} if number else {}, inside=lambda: bool(number))
        config = types.SimpleNamespace(CONFIG=types.SimpleNamespace(ADDON_ID='plugin.program.kodipovilwizard', USER_AGENT='us'))
        self.modules = {
            'xbmc': xbmc, 'xbmcgui': types.SimpleNamespace(Dialog=Dialog), 'xbmcvfs': types.SimpleNamespace(translatePath=self.where),
            'resources': types.ModuleType('resources'), 'resources.libs': types.SimpleNamespace(moving_talk=talk), 'resources.libs.moving_talk': talk,
            'resources.libs.common': types.SimpleNamespace(logging=types.SimpleNamespace(log=lambda text, level=1: self.lines.append(text))),
            'resources.libs.common.config': config,
            'resources.libs.patches': types.SimpleNamespace(povil_place=place, profile_age_guard=types.SimpleNamespace(active_policy=lambda: self.child))}
        self.modules['resources.libs'].own_folder = load(LIBS / 'own_folder.py', self.modules)
        self.up = load(LIBS / 'app_update.py', self.modules)
        self.up._open = self.open
        self.up.time = types.SimpleNamespace(time=lambda: self.now)
        self.up.shutil = types.SimpleNamespace(disk_usage=lambda path: types.SimpleNamespace(free=self.free), rmtree=shutil.rmtree)

    def where(self, path):
        for special, folder in (('special://temp/', 'temp'), ('special://masterprofile/', 'userdata'), ('special://home/', '')):
            if path.startswith(special):
                return os.path.join(self.folder, folder, *path[len(special):].split('/'))
        raise AssertionError(path)

    def order(self, what):
        self.orders.append(what)
        if self.opens and what.startswith('StartAndroidActivity("%s"' % self.opens):
            self.front = False

    def open(self, address, begin=0):
        self.calls.append((address.rsplit('/', 1)[1], begin))
        if address.endswith('app.json'):
            if self.listed is None:
                raise OSError('no network')
            return Answer(json.dumps(self.listed).encode('utf-8') if isinstance(self.listed, dict) else self.listed)
        answers = self.server.get('file')
        if answers:
            one = answers.pop(0)
            if isinstance(one, Exception):
                raise one
            return one(begin)
        return Answer(BYTES[begin:], 206 if begin else 200)

    def offer(self, asked=False, quiet=lambda asked: True):
        with mock.patch.dict(sys.modules, self.modules):
            return self.up.offer(self.monitor, asked, quiet)

    def do(self, what, *args):
        with mock.patch.dict(sys.modules, self.modules):
            return what(*args)

    def package(self):
        folder = os.path.join(self.folder, 'temp', 'povil-app')
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


class WhetherToAsk(unittest.TestCase):
    def test_an_older_kodi_is_asked_and_gets_the_new_one(self):
        kodi = Kodi(self)
        kodi.answers, kodi.opens = [True], 'com.android.packageinstaller'
        self.assertTrue(kodi.offer())
        self.assertEqual(len(kodi.asked), 1)
        self.assertIn('קודי 22 הסופי כבר כאן.', kodi.asked[0])
        self.assertIn(' 2 מגה', kodi.asked[0])
        self.assertEqual(kodi.told, [kodi.up.READY])
        kind = kodi.do(kodi.up.kind)
        path = os.path.join(kodi.where('special://temp/povil-app/'), 'Kodi-POV-IL-22-' + kind)
        self.assertEqual(kodi.orders[-1], 'StartAndroidActivity("com.android.packageinstaller","android.intent.action.VIEW",'
                                          '"application/vnd.android.package-archive","%s","268435457")' % path)
        self.assertEqual(Path(path).read_bytes(), BYTES)
        self.assertFalse(kodi.windows[0].open)

    def test_a_number_that_only_carries_newer_add_ons_asks_nobody(self):
        kodi = Kodi(self, number=12)
        kodi.listed.update(since=7)
        os.makedirs(kodi.where('special://temp/povil-app/'))
        self.assertFalse(kodi.offer(asked=True))
        self.assertEqual((kodi.asked, kodi.calls), ([], [('app.json', 0)]))
        self.assertFalse(os.path.isdir(kodi.where('special://temp/povil-app/')), 'what was brought for an earlier number stays for ever')

    def test_the_newest_is_not_asked(self):
        for number in (13, 14):
            kodi = Kodi(self, number=number)
            self.assertFalse(kodi.offer(asked=True))
            self.assertEqual(kodi.asked, [])

    def test_not_now_is_an_answer_for_a_few_days(self):
        kodi = Kodi(self)
        kodi.answers = [False]
        self.assertFalse(kodi.offer())
        kodi.now += 2 * 24 * 3600
        self.assertFalse(kodi.offer())
        self.assertEqual(len(kodi.asked), 1)
        kodi.answers = [False]
        kodi.offer(asked=True)                  # (whoever presses "check for updates" is asked)
        kodi.now += 4 * 24 * 3600
        kodi.answers = [False]
        kodi.offer()
        self.assertEqual(len(kodi.asked), 3)
        kodi.listed.update(number=14, since=14)         # another new Kodi is another question
        kodi.answers = [False]
        kodi.offer()
        self.assertEqual(len(kodi.asked), 4)
        self.assertEqual([call for call in kodi.calls if call[0] != 'app.json'], [])

    def test_a_clock_that_was_set_back_does_not_silence_it(self):
        kodi = Kodi(self)
        kodi.answers = [False, False]
        kodi.offer()
        kodi.now -= 500
        kodi.offer()
        self.assertEqual(len(kodi.asked), 2)

    def test_a_window_that_kodi_closed_is_no_answer(self):
        kodi = Kodi(self)
        kodi.answers = [None, False]
        kodi.offer()
        kodi.offer()
        self.assertEqual(len(kodi.asked), 2)

    def test_what_did_not_work_is_offered_on_the_next_day(self):
        kodi = Kodi(self)
        kodi.answers, kodi.server['file'] = [True, False, False], [OSError('gone')] * 5
        self.assertFalse(kodi.offer())
        self.assertEqual(kodi.told, [kodi.up.FAILED])
        kodi.offer()
        self.assertEqual(len(kodi.asked), 1)            # (whoever has no room is not told so every half an hour)
        kodi.offer(asked=True)
        self.assertEqual(len(kodi.asked), 2)            # (and whoever wants to try again, tries again)
        kodi.now += 25 * 3600
        kodi.offer()
        self.assertEqual(len(kodi.asked), 2)            # (the last word was "not now")
        broken = Kodi(self)
        broken.answers, broken.server['file'] = [True, False], [OSError('gone')] * 5
        broken.offer()
        broken.now += 25 * 3600
        broken.offer()
        self.assertEqual(len(broken.asked), 2)

    def test_not_now_also_answers_whoever_pressed_meanwhile(self):
        kodi = Kodi(self)
        kodi.answers, kodi.monitor.asked = [False], True
        kodi.offer(asked=False)
        self.assertFalse(kodi.monitor.asked)            # (the next look would ask the same thing at once)

    def test_whoever_stops_it_is_left_alone(self):
        kodi = Kodi(self)
        kodi.answers, kodi.stops = [True], 1
        self.assertFalse(kodi.offer())
        self.assertFalse(kodi.offer())
        self.assertEqual((len(kodi.asked), kodi.told, kodi.orders), (1, [], []))

    def test_it_waits_for_a_quiet_moment(self):
        kodi, asked = Kodi(self), []
        kodi.answers = [False]

        def quiet(now):
            asked.append(now)
            kodi.monitor.asked = len(asked) > 3
            return len(asked) > 4
        kodi.offer(quiet=quiet)
        self.assertEqual((asked, len(kodi.asked)), ([False] * 4 + [True], 1))
        kodi = Kodi(self)
        kodi.abort = True
        self.assertFalse(kodi.offer(quiet=lambda asked: False))
        self.assertEqual(kodi.asked, [])

    def test_a_child_and_a_plain_kodi_are_not_asked(self):
        kodi = Kodi(self)
        kodi.child = 'child'
        self.assertFalse(kodi.offer(asked=True))
        plain = Kodi(self, number=0)
        self.assertFalse(plain.offer(asked=True))
        self.assertEqual((kodi.calls, plain.calls), ([], []))

    def test_a_list_that_makes_no_sense(self):
        good = Kodi(self).listed
        for bad in (None, b'<html>', dict(good, since=0), dict(good, since=99), dict(good, files={}), dict(good, number='x'),
                    dict(good, files={kind: {'size': 10 ** 12, 'sha256': 'a' * 64} for kind in app_list.KINDS}),
                    dict(good, files={kind: {'size': 5, 'sha256': 'no'} for kind in app_list.KINDS})):
            kodi = Kodi(self)
            kodi.listed = bad
            self.assertFalse(kodi.offer(asked=True))
            self.assertEqual(kodi.asked, [])

    def test_the_words_of_the_list_stay_words(self):
        kodi = Kodi(self)
        kodi.listed['line'] = '[COLOR red]גרסה[/COLOR]\nחדשה' + ' מאוד' * 100
        line = kodi.do(kodi.up.read)['line']
        self.assertTrue(line.startswith('גרסה חדשה מאוד'), line)
        self.assertLessEqual(len(line), 160)
        kodi.listed['line'] = ''
        self.assertEqual(kodi.do(kodi.up.read)['line'], kodi.up.LINE)


class TheFile(unittest.TestCase):
    def fetch(self, kodi):
        return kodi.do(kodi.up.fetch, kodi.do(kodi.up.read), lambda done, of: kodi.steps.append(done), kodi.monitor)

    def test_it_goes_on_where_it_was_cut(self):
        kodi = Kodi(self)
        lost = OSError('DECRYPTION_FAILED_OR_BAD_RECORD_MAC')
        kodi.server['file'] = [lambda begin: Answer(BYTES, 200, 300000, lost), lambda begin: Answer(BYTES[begin:], 206, 1), lambda begin: Answer(BYTES[begin:], 206, 0)]
        path = self.fetch(kodi)
        self.assertEqual(Path(path).read_bytes(), BYTES)
        self.assertEqual([begin for name, begin in kodi.calls[1:]], [0, 300000, 300001, 300001])
        self.assertEqual(kodi.steps, sorted(kodi.steps))

    def test_a_server_that_begins_anew(self):
        kodi = Kodi(self)
        kodi.server['file'] = [lambda begin: Answer(BYTES, 200, 300000), lambda begin: Answer(BYTES, 200)]
        self.assertEqual(Path(self.fetch(kodi)).read_bytes(), BYTES)

    def test_whoever_stopped_goes_on_the_next_time(self):
        kodi = Kodi(self)
        kodi.server['file'] = [lambda begin: Answer(BYTES, 200, 300000)] + [OSError('gone')] * 5
        with self.assertRaises(OSError):
            self.fetch(kodi)
        self.assertEqual(len(kodi.package()), 1)
        self.fetch(kodi)
        self.assertEqual(kodi.calls[-1][1], 300000)
        calls = len(kodi.calls)
        self.fetch(kodi)                        # (whole already: whoever said no to Android the first time)
        self.assertEqual(kodi.calls[calls:], [('app.json', 0)])

    def test_another_file_is_not_taken(self):
        kodi = Kodi(self)
        kodi.server['file'] = [lambda begin: Answer(b'x' * len(BYTES))]
        with self.assertRaises(OSError):
            self.fetch(kodi)
        self.assertEqual(kodi.package(), [])

    def test_a_piece_of_an_older_number_leaves(self):
        kodi = Kodi(self)
        folder = kodi.where('special://temp/povil-app/')
        os.makedirs(folder)
        Path(folder, 'Kodi-POV-IL-22-64bit.apk.12.part').write_bytes(b'old')
        self.fetch(kodi)
        self.assertEqual(kodi.calls[-1][1], 0)
        self.assertEqual(len(kodi.package()), 1)

    def test_no_room(self):
        kodi = Kodi(self)
        kodi.free, kodi.answers = len(BYTES), [True]
        self.assertFalse(kodi.offer())
        self.assertEqual(kodi.told, [kodi.up.FULL % 3])
        self.assertEqual([call for call in kodi.calls if call[0] != 'app.json'], [])

    def test_kodi_closes_meanwhile(self):
        kodi = Kodi(self)
        kodi.answers = [True]

        def cut(begin):
            kodi.abort = True
            return Answer(BYTES)
        kodi.server['file'] = [cut]
        self.assertFalse(kodi.offer())
        self.assertEqual((kodi.told, kodi.orders), ([], []))


class TheLine(unittest.TestCase):
    def test_a_line_that_stands_still_is_left_soon(self):
        """A read that waits hears neither "stop" nor Kodi closing: Kodi gives a script five seconds."""
        kodi, given = Kodi(self), []
        answer = Answer(BYTES)
        answer.fp = types.SimpleNamespace(raw=types.SimpleNamespace(_sock=types.SimpleNamespace(settimeout=given.append)))
        kodi.server['file'] = [lambda begin: answer]
        kodi.answers = [True]
        kodi.offer()
        self.assertEqual(given, [kodi.up.STALLS])
        self.assertLess(kodi.up.STALLS, 5)


    def test_a_line_that_stops_in_the_middle_keeps_what_it_has_brought(self):
        """A read that waits for a whole piece throws away the part of it that came."""
        class Slow(Answer):
            def __init__(self, begin):
                super().__init__(BYTES[begin:], 206 if begin else 200)
                self.left = 3

            def read1(self, size=-1):
                self.left -= 1
                if self.left < 0:
                    raise OSError('timed out')
                return io.BytesIO.read1(self, 60000)

            def read(self, size=-1):
                raise AssertionError('it would wait for all of it')
        kodi = Kodi(self)
        kodi.server['file'], kodi.answers, kodi.opens = [Slow] * 9, [True], kodi.up.INSTALLERS[0]
        self.assertTrue(kodi.offer())
        self.assertEqual(kodi.told, [kodi.up.READY])
        begun = [begin for name, begin in kodi.calls if name != 'app.json']
        self.assertEqual(begun, list(range(0, len(BYTES), 180000)))


class WhichComputer(unittest.TestCase):
    def test_the_installer_takes_it(self):
        """windows.nsi refuses anything but Windows 10 and later with 64 bits: nobody brings 120 MB for that word."""
        kodi = Kodi(self, android=False)
        nsi = (ROOT / 'tools/kodi22/windows.nsi').read_text(encoding='utf-8-sig')
        self.assertIn('${RunningX64}', nsi)
        self.assertIn('${AtLeastWin10}', nsi)
        for around, major, fits in (({'PROCESSOR_ARCHITECTURE': 'AMD64'}, 10, True), ({'PROCESSOR_ARCHITECTURE': 'x86', 'PROCESSOR_ARCHITEW6432': 'AMD64'}, 10, True),
                                    ({'PROCESSOR_ARCHITECTURE': 'x86'}, 10, False), ({'PROCESSOR_ARCHITECTURE': 'AMD64'}, 6, False)):
            with mock.patch.dict(os.environ, around, clear=True), mock.patch.object(sys, 'getwindowsversion', lambda: types.SimpleNamespace(major=6, minor=2, platform_version=(major, 0, 26100)), create=True):
                self.assertEqual(kodi.up.fits(), fits, (around, major))

    def test_a_kodi_of_the_store(self):
        kodi = Kodi(self, android=False)
        for path, store in (('C:\\Program Files\\WindowsApps\\XBMCFoundation.Kodi_21.3_x64__4n2hpmxwrvr6p\\', True), ('C:\\Program Files\\Kodi POV IL\\', False)):
            kodi.up.xbmcvfs = types.SimpleNamespace(translatePath=lambda what: path)
            self.assertEqual(kodi.up.of_the_store(), store, path)


class IntoItsPlace(unittest.TestCase):
    def test_nobody_installs_applications_here(self):
        kodi = Kodi(self)
        kodi.answers = [True]
        self.assertFalse(kodi.offer())
        self.assertEqual(kodi.told, [kodi.up.READY, kodi.up.BY_HAND])
        self.assertEqual([re.search(r'"(.*?)"', one).group(1) for one in kodi.orders], list(kodi.up.INSTALLERS))

    def test_the_first_that_opens_it_is_the_last_that_is_asked(self):
        kodi = Kodi(self)
        kodi.answers, kodi.opens = [True], 'com.google.android.packageinstaller'
        self.assertTrue(kodi.offer())
        self.assertEqual(len(kodi.orders), 1)

    def test_windows_starts_the_installer_and_closes(self):
        kodi, started = Kodi(self, android=False), []
        kodi.answers = [True]
        with mock.patch('subprocess.Popen', lambda command, **more: started.append((command, more))), \
                mock.patch.dict(os.environ, {'PYTHONHOME': 'x', 'KODI_HOME': 'y', 'POVILTEST': 'z'}):
            self.assertTrue(kodi.offer())
        (command, more), = started
        path = re.fullmatch(r'"([^"]+)"', command)[1]                    # (not silent: only then it opens Kodi at the end)
        self.assertEqual((os.path.basename(path), Path(path).read_bytes()), ('Kodi-POV-IL-22-Setup.exe', BYTES))
        self.assertEqual({'PYTHONHOME', 'KODI_HOME', 'POVILTEST'} & set(more['env']), {'POVILTEST'})
        self.assertEqual((kodi.orders, kodi.told), (['Quit'], []))
        self.assertIn('קודי ייסגר', kodi.asked[0])

    def test_out_of_kodi_21_the_installer_hears_which_build_it_is(self):
        """A computer with two old builds: the installer took the one that nobody uses (a viewer, 1 Jan 2027)."""
        kodi, started = Kodi(self, number=0, android=False), []
        with mock.patch('subprocess.Popen', lambda command, **more: started.append(command)):
            self.assertTrue(kodi.do(lambda: kodi.up.bring(kodi.up.read())), kodi.lines)
        home = kodi.where('special://home/')
        self.assertRegex(started[0], r'^"[^"]+-Setup\.exe" /OLD="[^"]*[^"\\/]"$')         # (a \ before the last " would belong to it)
        self.assertEqual(os.path.normpath(started[0].split('/OLD=')[1].strip('"')), os.path.normpath(home))

    def test_windows_that_does_not_let_it_start(self):
        kodi = Kodi(self, android=False)
        kodi.answers = [True]
        with mock.patch('subprocess.Popen', side_effect=OSError(5, 'denied')):
            self.assertFalse(kodi.offer())
        self.assertEqual((kodi.orders, kodi.told), ([], [kodi.up.BY_HAND]))

    def test_the_installer_waits_and_opens_kodi(self):
        code = (ROOT / 'tools' / 'kodi22' / 'windows.nsi').read_text(encoding='utf-8-sig')
        self.assertIn('Call WaitUntilClosed', code)
        self.assertIn('${ElseIfNot} ${Silent}\n    Exec \'"$INSTDIR\\kodi.exe" -p\'', code.replace('\r', ''))


class TheList(unittest.TestCase):
    def folder(self, *names):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        for name in names:
            Path(folder, name).write_bytes(name.encode())
        return folder

    def test_the_app_understands_it(self):
        names = ['Kodi-POV-IL-22.0-povil.13-' + kind for kind in app_list.KINDS]
        made = app_list.listed(self.folder(*names), 13, {'kodi': 'k', 'since': 13, 'line': 'קודי חדש.'})
        kodi = Kodi(self)
        kodi.listed = made
        for android in (True, False):
            kodi.platform = 'Android' if android else 'Windows'
            name = 'Kodi-POV-IL-22.0-povil.13-' + kodi.do(kodi.up.kind)
            self.assertEqual(kodi.do(kodi.up.read), {'number': 13, 'since': 13, 'line': 'קודי חדש.', 'size': len(name), 'sha256': hashlib.sha256(name.encode()).hexdigest()})

    def test_what_is_refused(self):
        names = ['a-' + kind for kind in app_list.KINDS]
        about = {'kodi': 'k', 'since': 13, 'line': 'קודי חדש.'}
        for wrong in ({'since': 14}, {'since': 0}, {'line': ''}, {'line': 'א' * 161}, {'line': '[B]א[/B]'}):
            with self.assertRaises(SystemExit):
                app_list.listed(self.folder(*names), 13, dict(about, **wrong))
        for files in (names[:2], names + ['b-32bit.apk']):
            with self.assertRaises(SystemExit):
                app_list.listed(self.folder(*files), 13, about)

    def test_another_kodi_changes_the_list(self):
        """Whoever puts another Kodi into the app has to say from which number on it is there: or nobody would be asked."""
        about = json.loads((ROOT / 'tools' / 'kodi22' / 'app.json').read_text(encoding='utf-8'))
        self.assertEqual("KODI_NAME: 'kodi-%s'" % about['kodi'], re.search(r"KODI_NAME: '.*'", WORKFLOW).group(0))
        self.assertGreater(about['since'], 1 if 'rc2' not in about['kodi'] else 0)
        first = re.search(r'[A-Za-z\u0590-\u05FF]', about['line']).group(0)
        self.assertTrue('\u0590' <= first <= '\u05FF')

    def test_the_release_gets_it_last_and_where_the_app_looks(self):
        build, publish = WORKFLOW.split('\n  publish:')
        self.assertLess(build.index('app_list.py out "${VERSION##*.}" > app.json'), build.index('gh release create "$TAG"'))
        self.assertIn('../app.json', build[build.index('gh release create "$TAG"'):])
        self.assertLess(publish.index('--clobber Kodi-POV-IL-22-32bit.apk'), publish.index('--clobber app.json'))
        up = (LIBS / 'app_update.py').read_text(encoding='utf-8')
        self.assertIn("/releases/download/app22/'", up)
        for kind in app_list.KINDS:
            self.assertIn('Kodi-POV-IL-22-' + kind, publish)
        self.assertIn("FILE = 'app.json', 'Kodi-POV-IL-22-'", up)

    def test_the_live_update_looks_for_it(self):
        code = (LIBS / 'live_update.py').read_text(encoding='utf-8')
        loop = code[code.index('def _watch('):]
        self.assertLess(loop.index('state and current'), loop.index('app_update.offer(monitor, asked, lambda now: quiet(False, now))'))
        self.assertLess(loop.index('app_update.offer('), loop.index('monitor.rest('))


if __name__ == '__main__':
    unittest.main()
