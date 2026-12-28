"""How Onyx starts: the window before the home (Startup.xml), the script that is awake in it (wake12.py) and the timers behind them.

Kodi opens Startup.xml once at an ordinary start, and two or three times when a profile is opened: it loads the skin again behind it.
The home is read once, when the skin is there for good. A small Kodi stands here: it asks all the questions of a window or a timer
first and then does what was answered with yes, one after another, as the real one does (CGUIAction::ExecuteActions)."""
import contextlib
import importlib.util
import re
import sys
import threading
import time
import types
import unittest
import xml.etree.ElementTree as E
import zipfile
from pathlib import Path
from unittest import mock

from onyx_looks import LOOKS, SKIN, holds, whole

XML = SKIN / 'xml'
HOME, FIRST_ROW, SAFE = '10000', '1186', '1175'
AWAKE = 'RunScript(special://skin/scripts/wake12.py)'
PICKER = 'RunScript(special://skin/scripts/wake12.py,login_warm.py)'


class Kodi:
    """The properties of the home, the skin's own settings, and which window stands there."""

    def __init__(self, *settings, profiles=1, window='splash', first=HOME, wizard=True, **strings):
        self.settings, self.strings, self.profiles, self.first, self.wizard = set(settings), strings, profiles, first, wizard
        self.home, self.window, self.before, self.done = {}, window, '', []
        self.label = ''                                     # what the topmost dialog says in its label 1

    def __contains__(self, question):
        """What onyx_looks.holds() asks for every bare part of a condition."""
        part = lambda pattern: re.fullmatch(pattern, question)
        value = r'Window\(home\)\.Property\(([\w.]+)\)'
        if found := part(r'String\.IsEmpty\(%s\)' % value):
            return not self.home.get(found[1])
        if found := part(r'String\.IsEqual\(%s,([\w.]+)\)' % value):
            return self.home.get(found[1], '') == found[2]
        if found := part(r'String\.IsEmpty\(Skin\.String\((\w+)\)\)'):
            return not self.strings.get(found[1])
        if found := part(r'String\.IsEqual\(Skin\.String\((\w+)\),(\w+)\)'):
            return self.strings.get(found[1], '') == found[2]
        if found := part(r'Skin\.HasSetting\((\w+)\)'):
            return found[1] in self.settings
        if found := part(r'Window\.Previous\((\w+)\)'):
            return self.before == found[1]
        if found := part(r'Window\.IsActive\((\w+)\)'):
            return self.window == found[1]
        if found := part(r'String\.IsEqual\(Control\.GetLabel\(1\),(\S+)\)'):
            return self.label == found[1]
        known = {'Integer.IsEqual(System.ProfileCount,1)': self.profiles == 1, 'String.IsEqual(System.StartupWindow,10000)': self.first == HOME,
                 'System.AddonIsEnabled(plugin.program.kodipovilwizard)': self.wizard}
        if question not in known:
            raise AssertionError('the skin asks something this Kodi does not know: ' + question)
        return known[question]

    def do(self, actions):
        """The questions first, all of them; then the deeds."""
        for action in [action for condition, action in actions if not condition or holds(condition, self)]:
            action = action.replace('$INFO[System.StartupWindow]', self.first)
            self.done.append(action)
            if found := re.fullmatch(r'SetProperty\(([\w.]+),(.*),home\)', action):
                self.home[found[1]] = found[2]
            elif found := re.fullmatch(r'ClearProperty\(([\w.]+),home\)', action):
                self.home.pop(found[1], None)
            elif found := re.fullmatch(r'Skin\.SetString\((\w+),(.*)\)', action):
                self.strings[found[1]] = found[2]
            elif not re.match(r'(?:ReplaceWindow|ActivateWindow|RunScript)\(', action):
                raise AssertionError('the skin does something this Kodi does not know: ' + action)

    def opens(self, window, file='Startup.xml'):
        """A window comes up: what it does on its way in. The home or a dialog that it opens is only written down."""
        self.before, self.window, self.done = self.window, window, []
        self.do([(e.get('condition'), e.text) for e in E.parse(XML / file).getroot().findall('onload')])
        return self.done

    def startup(self):
        return self.opens('startup')

    def homes(self):
        return self.done.count('ReplaceWindow(%s)' % HOME)


def timer(name):
    return next(t for t in E.parse(XML / 'Timers.xml').getroot().findall('timer') if t.findtext('name') == name)


KNOWN = 'TopOwn_movie'          # the build's own chart was there at the last start: the first row is asked for at once


class TheWindowBeforeTheHome(unittest.TestCase):
    def test_an_ordinary_start(self):
        kodi = Kodi(KNOWN)
        kodi.startup()
        self.assertEqual(kodi.homes(), 1)
        self.assertEqual(kodi.done.count(AWAKE), 1)
        self.assertEqual(kodi.done[-2:], ['ReplaceWindow(%s)' % HOME, 'ActivateWindow(%s)' % FIRST_ROW], 'the home, and then the dialog that lets it go first')
        for place in ('five.run', 'd.run', 'inf.chores'):
            self.assertEqual(kodi.home[place], 'awake', place)
        self.assertEqual((kodi.home['inf.voice'], kodi.home['povil.community.movie'], kodi.home['povil.tab']), ('1', '1', 'movies'))
        self.assertNotIn('inf.login', kodi.home, 'the letters fall')
        self.assertLess(kodi.done.index(AWAKE), kodi.done.index('ReplaceWindow(%s)' % HOME), 'Python wakes up before Kodi reads the home')

    def test_a_build_that_is_not_known_here_yet(self):
        for kodi in (Kodi(), Kodi(KNOWN, wizard=False), Kodi(KNOWN, 'POVILChild'), Kodi(KNOWN, first='10025')):
            kodi.startup()
            self.assertNotIn(AWAKE, kodi.done)
            self.assertNotIn('five.run', kodi.home, 'nobody took the place of the living scripts: the timers start them')
            self.assertNotIn('ActivateWindow(%s)' % FIRST_ROW, kodi.done)
            self.assertEqual([x for x in kodi.done if x.startswith('ReplaceWindow')], ['ReplaceWindow(%s)' % kodi.first])

    def test_the_first_profile_of_a_session(self):
        """Out of "who is watching": the window, and once more when the skin has been loaded again."""
        kodi = Kodi(KNOWN, profiles=2, window='loginscreen')
        kodi.home['inf.early'] = '17.5'                     # somebody has been awake since that screen
        kodi.startup()
        self.assertEqual(kodi.homes(), 0, 'the skin is about to be loaded again')
        self.assertNotIn(AWAKE, kodi.done)
        kodi.startup()
        self.assertEqual(kodi.homes(), 1)
        self.assertNotIn(AWAKE, kodi.done, 'whoever was awake at that screen goes on')
        self.assertEqual(kodi.home['five.run'], 'awake')
        self.assertNotIn('inf.early', kodi.home, 'and hears from here that somebody was chosen')
        self.assertEqual((kodi.home['inf.login'], kodi.home['inf.stood']), ('1', '1'), 'the sign stands already')
        self.assertNotIn('ActivateWindow(%s)' % FIRST_ROW, kodi.done, 'the services are up by then')

    def test_the_first_profile_when_nobody_was_awake(self):
        kodi = Kodi(KNOWN, profiles=2, window='loginscreen')
        kodi.startup()
        kodi.startup()
        self.assertEqual((kodi.homes(), kodi.done.count(AWAKE)), (1, 1))

    def later(self, window):
        kodi = Kodi(KNOWN, profiles=2)
        kodi.startup()
        kodi.window = window
        kodi.home.update({'inf.begun': '1', 'inf.seen': '1', 'povil.rows.last': '1'})
        return kodi

    def test_every_later_profile(self):
        """In the middle of a session Kodi loads the skin twice behind it: the home comes with the third."""
        for window in ('loginscreen', 'home', 'shutdownmenu'):
            with self.subTest(window):
                kodi, homes = self.later(window), []
                for _ in range(3):
                    kodi.startup()
                    homes.append(kodi.homes())
                self.assertEqual(homes, [0, 0, 1])
                self.assertEqual(kodi.done.count(AWAKE), 1)
                self.assertNotIn('inf.seen', kodi.home, 'its opening is still to come')
                self.assertNotIn('inf.pass', kodi.home, 'and the next one counts from the start')
                self.assertNotIn('inf.begun', kodi.home)
                for _ in range(2):
                    kodi.window = 'home'
                    self.assertEqual([(kodi.startup(), kodi.homes())[1] for _ in range(3)], [0, 0, 1], 'as often as somebody changes')

    def test_the_skin_was_loaded_only_once(self):
        """Then nobody opens the window again, and the net below it does what the last pass would have done."""
        net = timer('povil_second')
        kodi = self.later('loginscreen')
        kodi.startup()
        kodi.startup()
        self.assertTrue(holds(net.findtext('start'), kodi))
        waited = holds(net.findtext('stop').replace('Integer.IsGreater(Skin.TimerElapsedSecs(povil_second),1)', 'Window.IsActive(startup)'), kodi)
        self.assertTrue(waited)
        kodi.done = []
        kodi.do([(e.get('condition'), e.text) for e in net.findall('onstop')])
        self.assertEqual(kodi.homes(), 1)
        kodi.window, kodi.done = 'home', []
        kodi.do([(e.get('condition'), e.text) for e in net.findall('onstop')])
        self.assertEqual(kodi.done, [], 'it was in time: nothing is opened twice')

    def test_keep_this_skin(self):
        """Kodi asks it after a skin was chosen, and opens this window when the answer is yes: the home is there already, behind the question."""
        keeps = timer('povil_kept')
        for ours in (True, False):
            with self.subTest('the home behind the question is %s' % ('ours' if ours else 'not ours')):
                kodi = Kodi(KNOWN)
                if ours:
                    kodi.startup()
                    kodi.home.update({'inf.begun': '1', 'povil.rows.last': '1'})
                kodi.window, kodi.label = 'yesnodialog', '$LOCALIZE[13123]'
                self.assertTrue(holds(keeps.findtext('start'), kodi))
                kodi.do([(e.get('condition'), e.text) for e in keeps.findall('onstart')])
                kodi.window = 'home'
                kodi.startup()
                self.assertEqual(kodi.homes(), 1)
                self.assertNotIn('inf.kept', kodi.home, 'asked and answered')
                if ours:
                    self.assertNotIn(AWAKE, kodi.done)
                    self.assertEqual((kodi.home['inf.begun'], kodi.home['povil.rows.last']), ('1', '1'), 'its films are still there')
                self.assertNotIn('ActivateWindow(%s)' % FIRST_ROW, kodi.done if ours else [])
        kodi.window, kodi.label = 'yesnodialog', '$LOCALIZE[106]'
        self.assertFalse(holds(keeps.findtext('start'), kodi), 'any other question of Kodi')

    def test_two_starts_that_ended_at_once(self):
        """With one profile the third start opens a quiet window that asks what to do; the home stays away, with everything that would run in it."""
        kodi = Kodi(KNOWN)
        kodi.startup()
        self.assertEqual(kodi.strings['LivingStarts'], '1')
        kodi = Kodi(KNOWN, LivingStarts='1')
        kodi.startup()
        self.assertEqual((kodi.strings['LivingStarts'], kodi.homes()), ('2', 1))
        kodi = Kodi(KNOWN, LivingStarts='2')
        kodi.startup()
        self.assertEqual([x for x in kodi.done if x.startswith(('ReplaceWindow', 'ActivateWindow'))], ['ReplaceWindow(%s)' % SAFE])
        kodi = Kodi(KNOWN, LivingStarts='2', profiles=2)
        kodi.startup()
        self.assertEqual(kodi.homes(), 1, 'with several profiles nobody counts')

    def test_the_viewers_own_first_tab(self):
        kodi = Kodi(KNOWN, 'StudioResumeFirst')
        kodi.startup()
        self.assertEqual((kodi.home['povil.tab'], kodi.home.get('povil.tab.movies')), ('continue', None))
        kodi = Kodi(KNOWN, 'StudioResumeFirst', 'POVILHideTab_continue')
        kodi.startup()
        self.assertEqual((kodi.home['povil.tab'], kodi.home['povil.tab.movies']), ('movies', '1'))


class TheScreenOfFaces(unittest.TestCase):
    FILES = ('xml/LoginScreen.xml', 'resources/login/ProfileLogin.xml')

    def test_it_wakes_python_up(self):
        for name in self.FILES:                             # (the Wizard puts the second in place of the first)
            deeds = [e.text for e in E.parse(SKIN / name).getroot().findall('onload')]
            self.assertEqual(deeds, [PICKER], name)

    def test_its_signs_are_read_when_they_are_seen(self):
        """Kodi loads a constant picture with its window, seen or not: here a dozen that belong to other moments."""
        for name in self.FILES + ('xml/Startup.xml',):
            for texture in E.parse(SKIN / name).getroot().iter('texture'):
                if '/five/t/' in (texture.text or ''):
                    self.assertTrue(texture.text.startswith('$'), (name, texture.text))


class ARowBehindADialog(unittest.TestCase):
    def test_it_is_not_taken_for_an_empty_one(self):
        """Behind a dialog Kodi's timers read every list as empty, and a row with films in it was asked for again, and again."""
        found = 0
        for t in E.parse(XML / 'Timers.xml').getroot().findall('timer'):
            if any((e.text or '').startswith('SetProperty(povil.retry.') for e in t):
                found += 1
                self.assertIn('NumItems', t.findtext('start'), t.findtext('name'))
                self.assertIn('!System.HasActiveModalDialog', t.findtext('start'), t.findtext('name'))
        self.assertGreater(found, 20)


class TheLooksBefore(unittest.TestCase):
    def test_each_opens_with_its_own_window(self):
        """The first window of today waits for a script and a sign of today: a look from before brings its own along."""
        for name in ('onyx4', 'onyx3'):
            with zipfile.ZipFile(SKIN / 'looks' / (name + '.zip')) as pack:
                startup = pack.read('xml/Startup.xml').decode('utf-8')
            self.assertNotIn('wake12', startup, name)
            self.assertNotIn('inf.pass', startup, name)
            self.assertIn('ReplaceWindow($INFO[System.StartupWindow])', startup, name)

    def test_they_ask_where_the_build_is(self):
        """In the app that carries the build inside nothing lies in the viewer's folder before the first update."""
        place = re.compile(r'special://home/addons/(?!skin\.povil\.onyx)[\w.]+')
        for pack in sorted((SKIN / 'looks').glob('*.zip')):
            with zipfile.ZipFile(pack) as z:
                for name in z.namelist():
                    if name.endswith('.xml'):
                        self.assertEqual(place.findall(z.read(name).decode('utf-8')), [], (pack.name, name))
                    elif name.endswith('.py'):
                        for line in z.read(name).decode('utf-8').split('\n'):
                            if place.search(line):
                                self.assertIn('povil_place.', line, (pack.name, name))
        for name in ('Home.xml', 'Startup.xml', 'LoginScreen.xml', 'Timers.xml'):
            self.assertEqual(place.findall((XML / name).read_text('utf-8')), [], name)


class TheWeather(unittest.TestCase):
    """A window that lies over every other one asked for it before it asked whether anybody wants to see it: Kodi went for the weather at every opening. With no weather add-on nothing comes; but Kodi 22
    writes all of its settings after it, and waits for its main thread, which had just begun to close (28 Dec 2026: Kodi stood there for ever)."""
    @staticmethod
    def looks():
        return [('living', SKIN)] + [(name, whole(name)) for name in LOOKS]

    def test_only_for_somebody_who_shows_it(self):
        asks = re.compile(r'Weather\.(?:IsFetched|IsUpdating|Conditions|Temperature|Location|FanartCode|Data|LastUpdated)\b')
        for look, folder in self.looks():
            places = 0
            for path in sorted((folder / 'xml').glob('*.xml')):
                if path.name == 'MyWeather.xml':
                    continue
                for each in E.parse(path).getroot().iter():
                    for text in [each.text or ''] + list(each.attrib.values()):
                        if asks.search(text):
                            places += 1
                            self.assertEqual((each.tag, text), ('visible', 'Skin.HasSetting(ShowWeather) + !Skin.HasSetting(DebugInfo) + !String.IsEmpty(Weather.Plugin) + Weather.IsFetched'), (look, path.name))
            self.assertEqual(places, 1, look)

    def test_what_kodi_asks_first(self):
        """Kodi goes through the conditions of a control in the order in which they stand, and stops at the first that does not hold."""
        for name, folder in self.looks():
            root = E.parse(folder / 'xml/Includes.xml').getroot()
            box = next(i for i in root.iter('include') if i.get('name') == 'Weather')[0]
            self.assertTrue(box.find('visible').text.startswith('Skin.HasSetting(ShowWeather) + '), name)


class ItsMarks(unittest.TestCase):
    """The start leaves its marks on the home, where everybody may leave some. "The home has begun" was called inf.go for a day, as the page
    of a film calls its way into another film, and every page showed "more like this" over itself (28 Dec 2026)."""

    def test_nobody_else_uses_their_names(self):
        words = {f.name: f.read_text(encoding='utf-8') for f in SKIN.rglob('*') if f.suffix in ('.xml', '.py')}
        for pack in sorted((SKIN / 'looks').glob('*.zip')):
            with zipfile.ZipFile(pack) as looks:
                words.update({pack.name + ' ' + name: looks.read(name).decode('utf-8', 'replace') for name in looks.namelist() if name.endswith(('.xml', '.py'))})
        start = {'Startup.xml', 'Custom_1186_First.xml', 'Home.xml', 'ChildHome.xml', 'LoginScreen.xml', 'ProfileLogin.xml', 'Timers.xml', 'wake12.py'}
        uses = lambda mark: {name for name, text in words.items() if mark in text and re.search(r'(?<![\w.])%s(?![\w.])' % re.escape(mark), text)}
        for mark in ('inf.begun', 'inf.been', 'inf.pass', 'inf.kept', 'inf.stood', 'inf.stand', 'inf.login', 'inf.chores', 'inf.voice', 'inf.early', 'inf.none',
                     'povil.hold'):
            self.assertTrue(uses(mark), mark + ' is no mark any more')
            self.assertLessEqual(uses(mark), start, mark)
        self.assertEqual({'inf61.py', 'DialogVideoInfo.xml'}, {re.split('[ /]', name)[-1] for name in uses('inf.go')}, 'the way from one film into another')


class TheGreeting(unittest.TestCase):
    """The first opening of all (hello5.py): somebody new is welcomed, and whoever had the build already is told what is new."""
    APP, CAME, SAID = 'povil-inside.json', 'kodi21_settings.json', 'Skin.HasSetting(PovilNew)'

    def hello(self, *files, said=()):
        fakes = {'living60': types.SimpleNamespace(vis=lambda question: question in said), 'xbmc': types.SimpleNamespace(),
                 'xbmcgui': types.SimpleNamespace(WindowXMLDialog=object), 'xbmcvfs': types.SimpleNamespace(exists=lambda path: path.split('/')[-1] in files)}
        with mock.patch.dict(sys.modules, fakes), mock.patch.object(sys, 'dont_write_bytecode', True):
            spec = importlib.util.spec_from_file_location('hello5_for_tests', SKIN / 'scripts/hello5.py')
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        return module

    def test_in_the_app_it_is_known_before_the_wizard_has_said_so(self):
        for files, said, new in (((), (), False), ((self.CAME,), (), False), ((self.APP,), (), True), ((self.APP, self.CAME), (), False),
                                 ((), (self.SAID,), True), ((self.APP, self.CAME), (self.SAID,), True)):
            with self.subTest(files=files, said=said):
                self.assertEqual(bool(self.hello(*files, said=said).newcomer()), new)

    def test_somebody_new_is_not_told_of_a_look_they_never_had(self):
        hello = self.hello()
        new = (hello.FIRST,) + hello.PAGES[1:-1] + (hello.LAST,)
        self.assertEqual(len(new), len(hello.PAGES), 'its last page is known by its number')
        self.assertIn('לעיצוב הקודם', hello.PAGES[-1][3])
        for page in new:
            self.assertNotIn('הקודם', page[3])
        self.assertIn('ברוכים הבאים', new[0][3])


class Awake(unittest.TestCase):
    """wake12.py itself, with a Kodi of plain objects round it."""

    def setUp(self):
        self.home, self.login, self.closing, self.ran, self.log = {}, False, False, [], []
        self.skin, self.whose = 'skin.povil.onyx', '/profiles/one/'
        self.told = False                                   # (Kodi 21: the word that it closes comes to the thread that made the monitor, while that one waits)

        def wait(seconds):
            time.sleep(min(seconds, .01))
            if threading.current_thread() is self.listens:
                self.told = self.closing
            return self.told
        monitor = types.SimpleNamespace(abortRequested=lambda: self.told, waitForAbort=wait)
        window = types.SimpleNamespace(getProperty=lambda name: self.home.get(name, ''), setProperty=self.home.__setitem__, clearProperty=lambda name: self.home.pop(name, None))
        xbmc = types.SimpleNamespace(Monitor=lambda: monitor, LOGWARNING=2, log=lambda text, level=1: self.log.append(text), executebuiltin=self.ran.append, playSFX=lambda name: self.ran.append('sound'),
                                     getSkinDir=lambda: self.skin, getCondVisibility=lambda question: question == 'Window.IsActive(loginscreen)' and self.login)
        gui = types.SimpleNamespace(Window=lambda number: window)
        vfs = types.SimpleNamespace(translatePath=lambda path: self.whose if path == 'special://profile/' else path, exists=lambda path: True, File=lambda path: mock.Mock())
        addon = types.SimpleNamespace(Addon=lambda name: types.SimpleNamespace(getAddonInfo=lambda key: '/wizard'))
        lives = lambda name, place: lambda: (self.home.__setitem__(place, 'its own mark'), self.ran.append(name))          # (a living script says first that it lives)
        self.five = types.SimpleNamespace(early=lambda titles: self.ran.append(('early', len(titles))), main=lives('five', 'five.run'))
        self.deep = types.SimpleNamespace(main=lives('deep', 'd.run'))
        self.row = types.SimpleNamespace(prepare=self.prepare)
        self.titles = [types.SimpleNamespace(getArt=lambda kind: '')] * 10
        self.modules = {'xbmc': xbmc, 'xbmcgui': gui, 'xbmcvfs': vfs, 'xbmcaddon': addon, 'five5': self.five, 'deep62': self.deep, 'first_row': self.row,
                        'login_warm': types.SimpleNamespace(main=lambda: self.ran.append('warm')), 'ask62': types.SimpleNamespace(late=[])}
        for change in (mock.patch.dict(sys.modules, self.modules), mock.patch.object(sys, 'path', list(sys.path)), mock.patch.object(sys, 'dont_write_bytecode', True)):
            change.start()
            self.addCleanup(change.stop)
        self.addCleanup(sys.setswitchinterval, sys.getswitchinterval())

    def prepare(self, then=None, still=None):
        """first_row.py's own (it listens while it waits)."""
        then(self.titles)
        while still and still():
            self.modules['xbmc'].Monitor().waitForAbort(.005)
        return True

    def script(self):
        spec = importlib.util.spec_from_file_location('wake12_for_tests', SKIN / 'scripts/wake12.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.WHEN = {}
        return module

    @contextlib.contextmanager
    def running(self, *words):
        with mock.patch.object(sys, 'argv', ['wake12.py', *words]):
            module = self.script()
            module.thread = self.listens = thread = threading.Thread(target=module.main, daemon=True)
            thread.start()
            try:
                yield module
            finally:
                thread.join(20)
        self.assertFalse(thread.is_alive())

    def until(self, what):
        end = time.time() + 5
        while not what() and time.time() < end:
            time.sleep(.005)
        self.assertTrue(what())

    def kodi_opens_the_home(self):
        """What Startup.xml says there (TheWindowBeforeTheHome)."""
        self.home.update({'five.run': 'awake', 'd.run': 'awake', 'inf.voice': '1', 'inf.stood': '1', 'five.at': 'somebody'})
        self.home.pop('inf.early', None)

    def test_an_ordinary_start(self):
        self.kodi_opens_the_home()
        with self.running():
            self.until(lambda: 'five' in self.ran and 'deep' in self.ran)
        self.assertEqual(self.home['inf.seen'], '1', 'the opening ends when its letters stand and the films do')
        self.assertIn('sound', self.ran)
        self.assertEqual(self.ran.count('five'), 1)
        self.assertLess(self.ran.index(('early', 10)), self.ran.index('five'), 'who stands in the first row is told before the home is there')
        self.assertEqual(self.modules['ask62'].late, [False], 'and Kodi is not asked whether it closes: it would answer when it has read the home')
        self.assertNotIn('Dialog.Close(1186,true)', self.ran, 'the Wizard does that when the row has come')

    def test_at_who_is_watching(self):
        self.login = True
        with self.running('login_warm.py'):
            self.until(lambda: 'warm' in self.ran and ('early', 10) in self.ran)
            self.assertNotIn('five', self.ran, 'nobody was chosen yet')
            self.assertEqual(self.modules['ask62'].late, [], 'somebody may leave before Python was awake: here it asks')
            self.assertTrue(self.home['inf.early'])
            self.login = False
            self.kodi_opens_the_home()
            self.until(lambda: 'five' in self.ran and 'deep' in self.ran)

    def test_kodi_closes_a_moment_after_the_start(self):
        """What has to be looked after is done some seconds later. Nobody waits for that when Kodi closes; and it is told to the one who listens only."""
        for whose in ('awake', 'somebody else\'s'):
            with self.subTest(whose):
                self.kodi_opens_the_home()
                self.home['five.run'], self.closing, self.told = whose, False, False
                self.home['inf.chores'] = 'awake'
                with self.running() as module:
                    module.WHEN = {'guests': 'true'}
                    self.until(lambda: 'deep' in self.ran and self.home.get('inf.chores') not in (None, 'awake'))
                    self.ran.clear()
                    module.guests = lambda: self.ran.append('guests')
                    begun, self.closing = time.time(), True
                self.assertLess(time.time() - begun, 2)
                self.assertNotIn('guests', self.ran)

    def test_only_the_newest_goes_on(self):
        """Kodi opens that screen three times when somebody leaves another profile than the first, and each time this script starts."""
        self.login = True
        with self.running('login_warm.py') as first:
            self.until(lambda: self.home.get('inf.early') == first.ME)
            time.sleep(.01)
            with self.running('login_warm.py') as second:
                self.until(lambda: self.home.get('inf.early') == second.ME)
                self.assertNotEqual(first.ME, second.ME)
                self.until(lambda: not first.thread.is_alive())
                self.assertTrue(second.picker())
                self.assertEqual(self.ran.count('five'), 0)
                self.login = False
                self.kodi_opens_the_home()
                self.until(lambda: 'deep' in self.ran)
        self.assertEqual(self.ran.count('five'), 1)
        self.assertEqual(self.ran.count('deep'), 1)

    def test_that_screen_is_gone_already(self):
        with self.running('login_warm.py'):
            pass
        self.assertEqual((self.ran, self.home), ([], {}), 'Startup.xml starts a new one')

    def test_the_chosen_profile_has_another_skin(self):
        self.login = True
        with self.running('login_warm.py'):
            self.until(lambda: 'warm' in self.ran)
            self.skin = 'skin.estuary'
            self.login = False
        self.assertNotIn('five', self.ran)
        self.assertNotIn('inf.early', self.home)

    def test_kodi_closes_at_that_screen(self):
        self.login = True
        with self.running('login_warm.py'):
            self.until(lambda: 'warm' in self.ran)
            self.closing = True
        self.assertNotIn('five', self.ran)

    def test_a_wizard_that_does_not_know_it_yet(self):
        del self.row.prepare
        sys.modules['first_row'] = None
        self.kodi_opens_the_home()
        with self.running():
            self.until(lambda: 'five' in self.ran)
        self.assertNotIn('inf.voice', self.home, "the skin's timers end the opening")
        self.assertIn('Dialog.Close(1186,true)', self.ran, "nobody else lets Kodi's services go before six seconds are over")
        window = E.parse(XML / 'Custom_1186_First.xml').getroot()
        self.assertIn(('!String.IsEmpty(Window(home).Property(povil.rows.last))', 'Dialog.Close(1186,true)'), [(e.get('condition'), e.text) for e in window.findall('onload')])
        self.assertEqual(self.home['povil.rows.last'], '0', 'and when it is not there yet, it goes as it comes')
        self.home['povil.rows.last'] = '1798326000.5'
        self.kodi_opens_the_home()
        with self.running():
            pass
        self.assertEqual(self.home['povil.rows.last'], '1798326000.5', 'a row has come meanwhile')

    def test_a_living_script_that_cannot_be_read(self):
        sys.modules['five5'] = None
        self.kodi_opens_the_home()
        with self.running():
            self.until(lambda: 'RunScript(special://skin/scripts/five5.py)' in self.ran)


if __name__ == '__main__':
    unittest.main()
