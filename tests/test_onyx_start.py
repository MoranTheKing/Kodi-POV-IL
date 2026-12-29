"""How Onyx starts: the window before the home (Startup.xml), the script that is awake in it (wake12.py) and the timers behind them.

Kodi opens Startup.xml once at an ordinary start, and two or three times when a profile is opened: it loads the skin again behind it.
The home is read once, when the skin is there for good. A small Kodi stands here: it asks all the questions of a window or a timer
first and then does what was answered with yes, one after another, as the real one does (CGUIAction::ExecuteActions)."""
import contextlib
import importlib.util
import os
import re
import sys
import tempfile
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

    def test_the_build_changes_the_skin(self):
        """Its menu answers "keep this skin?" in the same moment, and no timer sees the question. The home behind it has asked for its films by then, and may have got them:
        the start waited six seconds for somebody to say so once more."""
        for seen in ({}, {'inf.kept': '1'}):                # (a timer may have seen it all the same)
            said = {'POVIL.SkinConfirmed': 'skin.povil.onyx', 'povil.rows.last': '1798326000.5', **seen}
            with self.subTest('the first home of this session', seen=seen):
                kodi = Kodi(KNOWN, window='home', HomeWas='0a1b2c3d')
                kodi.home.update(said)
                kodi.startup()
                self.assertEqual((kodi.homes(), kodi.done.count(AWAKE)), (1, 1))
                self.assertEqual(kodi.home['povil.rows.last'], '1798326000.5', 'nobody says it again')
                self.assertNotIn('ActivateWindow(%s)' % FIRST_ROW, kodi.done, 'the services have been up for long: nobody is held back')
                self.assertNotIn('povil.hold', kodi.home)
                self.assertEqual((kodi.home['five.run'], kodi.home.get('inf.was')), ('awake', '1'), 'the home as it was, until the living one stands')
            with self.subTest('ours was here before', seen=seen):
                kodi = Kodi(KNOWN)
                kodi.startup()
                kodi.home.update({**said, 'inf.begun': '1', 'inf.seen': '1', 'povil.focus': '9736'})
                kodi.window = 'home'
                kodi.startup()
                self.assertEqual(kodi.homes(), 1, 'at once: nobody loads the skin again')
                self.assertNotIn(AWAKE, kodi.done)
                self.assertNotIn('inf.pass', kodi.home)
                self.assertEqual((kodi.home['inf.begun'], kodi.home['povil.rows.last']), ('1', '1798326000.5'), 'its films are still there')
                self.assertNotIn('povil.focus', kodi.home, 'it begins with its first tab, not where Kodi has put the focus')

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


class NothingToContinue(unittest.TestCase):
    """Whoever begins with "continue watching" and has seen everything to its end: the opening stood for ten seconds, and the home's own scripts began after twenty-four (28 Dec 2026)."""
    TAB, SAID = 'String.IsEqual(Window(home).Property(povil.tab),%s)', 'Window(home).Property(povil.rows.last)'
    HOME = {'Window.IsVisible(home)', 'Skin.TimerIsRunning(povil_sign)', 'String.IsEmpty(Window(home).Property(inf.seen))', 'String.IsEmpty(Window(home).Property(inf.begun))',
            'String.IsEmpty(Window(home).Property(inf.voice))'}

    def test_the_home_opens_when_its_lists_have_answered(self):
        starts = {t.findtext('name'): t.findtext('start') for t in E.parse(XML / 'Timers.xml').getroot().findall('timer')}
        for tab, lists in (('continue', (5101, 5102, 5103)), ('favourites', range(5061, 5069))):
            for name in ('povil_open', 'povil_go'):
                with self.subTest(tab, timer=name):
                    opens = lambda *more, tab=tab: holds(starts[name], self.HOME | {self.TAB % tab} | set(more))
                    deep = 'povil_deep_' + tab
                    self.assertFalse(opens('String.IsEmpty(Window(home).Property(povil.deep.%s))' % tab), 'the rows further down have not been asked for yet')
                    self.assertFalse(opens('Skin.TimerIsRunning(%s)' % deep), 'they are asked for in this very turn')
                    self.assertIn(deep, starts)
                    self.assertLess(deep, name, '(Kodi goes through its timers by their names: whoever has only just let them load is still running then)')
                    asked = 'String.IsEmpty(%s)' % self.SAID
                    self.assertFalse(opens(asked), 'nobody has answered yet')
                    self.assertTrue(opens(), 'there is nothing, and nothing comes')
                    for one in lists:
                        self.assertFalse(opens('Container(%d).IsUpdating' % one), one)
                    self.assertFalse(opens('System.HasActiveModalDialog'), 'behind a dialog every list looks empty')
                    self.assertFalse(opens(tab='movies'), 'elsewhere there is always something: it is waited for')
                    self.assertTrue(opens('Integer.IsGreater(Container(5011).NumItems,0)', tab='movies'))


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
        start = {'Startup.xml', 'Custom_1186_First.xml', 'Home.xml', 'ChildHome.xml', 'LoginScreen.xml', 'ProfileLogin.xml', 'Timers.xml', 'Pointer.xml', 'wake12.py'}
        uses = lambda mark: {name for name, text in words.items() if mark in text and re.search(r'(?<![\w.])%s(?![\w.])' % re.escape(mark), text)}
        for mark in ('inf.begun', 'inf.been', 'inf.pass', 'inf.kept', 'inf.stood', 'inf.stand', 'inf.login', 'inf.chores', 'inf.voice', 'inf.early', 'inf.none',
                     'povil.hold', 'inf.was', 'inf.shot', 'inf.inside', 'inf.beat.'):
            self.assertTrue(uses(mark), mark + ' is no mark any more')
            self.assertLessEqual(uses(mark), start, mark)
        self.assertEqual({'inf61.py', 'DialogVideoInfo.xml'}, {re.split('[ /]', name)[-1] for name in uses('inf.go')}, 'the way from one film into another')


class ItsPicture(unittest.TestCase):
    """The home as it was seen first at an earlier start: what Kodi shows before it has a skin, and then in front of the living home until that one's first row stands."""
    THERE = [('inf.was', '1'), ('inf.seen', '1'), ('inf.stood', '1')]

    def says(self, kodi):
        return [(name, kodi.home.get(name)) for name, _ in self.THERE]

    def test_who_sees_it(self):
        kodi = Kodi(KNOWN, HomeWas='0123abcd')
        kodi.home['inf.was'] = '1'                          # (nothing is left of an earlier start)
        kodi.startup()
        self.assertEqual(kodi.done[0], 'ClearProperty(inf.was,home)')
        self.assertEqual(self.says(kodi), self.THERE, 'and there is no opening behind it')
        self.assertLess(kodi.done.index('SetProperty(inf.was,1,home)'), kodi.done.index('ReplaceWindow(%s)' % HOME))
        for why, other in (('there is none', Kodi(KNOWN)), ('a child', Kodi(KNOWN, 'POVILChild', HomeWas='0123abcd')), ('it begins with what was not finished', Kodi(KNOWN, 'StudioResumeFirst', HomeWas='0123abcd')),
                           ('nobody is awake to take it away', Kodi(HomeWas='0123abcd')), ('no build', Kodi(KNOWN, wizard=False, HomeWas='0123abcd')), ('Kodi begins elsewhere', Kodi(KNOWN, first='10025', HomeWas='0123abcd')),
                           ('two starts that ended at once', Kodi(KNOWN, HomeWas='0123abcd', LivingStarts='2'))):
            with self.subTest(why):
                other.startup()
                self.assertNotIn('inf.was', other.home)

    def test_a_profile_that_was_chosen(self):
        """Kodi loads the skin once more behind that window. In the first round the skin still has the settings of whoever was there before: the window looks for the picture itself
        (inf.inside, in the app only). In the second it is known whose home comes."""
        for theirs, says in (({'HomeWas': '0123abcd'}, self.THERE), ({}, [('inf.was', None), ('inf.seen', None), ('inf.stood', '1')])):
            kodi = Kodi(KNOWN, profiles=2, window='loginscreen', HomeWas='somebody')
            kodi.home.update({'inf.early': '17.5', 'inf.inside': '1'})
            kodi.startup()
            self.assertEqual((kodi.home.get('inf.was'), kodi.home['inf.inside'], kodi.homes()), (None, '1', 0))
            kodi.strings = theirs
            kodi.startup()
            self.assertEqual((self.says(kodi), kodi.homes()), (says, 1))

    def test_somebody_had_gone_into_the_row_before(self):
        """It is said in the home's window, which outlives a change of the profile: the next one's row stood at its tenth film, and their picture went at once."""
        kodi = Kodi(KNOWN, profiles=2, window='loginscreen', HomeWas='0123abcd')
        kodi.home.update({'povil.top.used.5011': '1', 'povil.top.used.5021': '1'})
        kodi.startup()
        self.assertEqual([x for x in kodi.home if x.startswith('povil.top.used')], [])

    def pictures(self, file):
        return [g for g in E.parse(XML / file).getroot().iter('control') if g.get('description') == 'the home as it was']

    def test_the_same_one_in_both_windows(self):
        (before,), (home,) = self.pictures('Startup.xml'), self.pictures('Home.xml')
        was, inside = '!String.IsEmpty(Window(home).Property(inf.was))', '!String.IsEmpty(Window(home).Property(inf.inside))'
        self.assertEqual((before.findtext('visible'), home.findtext('visible')), ('[%s | %s]' % (was, inside), was))
        plain = lambda c: (c.tag, sorted(c.attrib.items()), (c.text or '').strip(), [plain(x) for x in c])
        seen = lambda g: [plain(c) for c in g.findall('control')]
        self.assertEqual(seen(before), seen(home), 'nothing moves when one takes the place of the other')
        picture = home.find('control/texture')
        script = (SKIN / 'scripts/wake12.py').read_text(encoding='utf-8')
        self.assertIn("ROOM = 'special://profile/addon_data/skin.povil.onyx/'", script)
        self.assertIn("WAS = ROOM + 'home.jpg'", script)
        self.assertTrue(picture.text.endswith('special://profile/addon_data/skin.povil.onyx/home.jpg'))
        self.assertTrue((SKIN / 'media' / picture.get('fallback')).is_file(), 'a picture that is gone is no black screen')
        self.assertEqual([c.get('type') for c in home.findall('control')], ['image', 'label', 'label'], 'and the clock and the date of today')
        inside_home = E.parse(XML / 'Home.xml').getroot()
        for at, what in enumerate(('clock', 'date')):
            own = next(c for c in inside_home.iter('control') if c.get('type') == 'label' and c.get('description') == what)
            copy = home.findall('control')[1 + at]
            for tag in ('left', 'top', 'width', 'height', 'font', 'align', 'aligny', 'label'):
                self.assertEqual(copy.findtext(tag), own.findtext(tag), (what, tag))
            self.assertIn('!String.IsEqual(Window(home).Property(inf.shot),2)', own.findtext('visible'), 'the picture is taken without it')
        self.assertEqual([a.get('time') for a in home.findall('animation') if (a.text or '') == 'Hidden'], ['350'], 'the lights go up softly')

    def test_the_mouse_is_not_in_it(self):
        for picture in E.parse(XML / 'Pointer.xml').getroot().iter('control'):
            away, = [a for a in picture.findall('animation') if 'inf.shot' in (a.get('condition') or '')]
            self.assertEqual((away.text, away.get('effect'), away.get('start'), away.get('end'), away.get('reversible')), ('Conditional', 'fade', '0', '0', 'false'), 'and it comes back')

    def test_it_never_stays(self):
        """The awake script takes it away. If there is none, the skin does; if that one is stuck, Kodi's own clock."""
        self.assertIn(('!String.IsEmpty(Window(home).Property(inf.was))', 'AlarmClock(inf.was,ClearProperty(inf.was,home),00:09,silent)'),
                      [(e.get('condition'), e.text) for e in E.parse(XML / 'Home.xml').getroot().findall('onload')])
        net = timer('povil_was')
        self.assertEqual(net.findtext('onstart'), 'ClearProperty(inf.was,home)')
        for part in ('!String.IsEmpty(Window(home).Property(inf.was))', 'Window.IsVisible(home)', 'Integer.IsGreater(Container(5011).NumItems,0)'):
            self.assertIn(part, net.findtext('start'))

    def test_an_older_look_takes_it_down(self):
        """Nobody looks after it there: the build's own first picture comes back (media_installer.py of the favourites)."""
        with tempfile.TemporaryDirectory() as raw:
            place = Path(raw) / 'splash.jpg'
            modules = {'xbmc': types.SimpleNamespace(), 'xbmcgui': types.SimpleNamespace(), 'ask62': types.SimpleNamespace(), 'povil_place': types.SimpleNamespace(),
                       'xbmcvfs': types.SimpleNamespace(translatePath=lambda path: str(place) if path == 'special://home/media/splash.jpg' else path, exists=lambda path: False)}
            with mock.patch.dict(sys.modules, modules), mock.patch.object(sys, 'dont_write_bytecode', True), mock.patch.object(sys, 'argv', ['look60.py']):
                spec = importlib.util.spec_from_file_location('look60_for_tests', SKIN / 'scripts/look60.py')
                look = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(look)
                look.unhang()                               # (there may be none)
                for what, stays in ((b'\xff\xd8\xff\xfe\x00\x18povil:home 0123abcd\x00 the home', False), (b"\xff\xd8 the build's own", True)):
                    place.write_bytes(what)
                    look.unhang()
                    self.assertEqual(place.exists(), stays)
        source = (SKIN / 'scripts/look60.py').read_text(encoding='utf-8')
        self.assertRegex(source, r"if name != 'living':\n +unhang\(\)\n")


class TheCamera(unittest.TestCase):
    """wake12.py takes the picture: a small Kodi with a folder of its own."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / 'home/media').mkdir(parents=True)
        self.strings, self.ran, self.log, self.home = {}, [], [], {'povil.tab': 'movies', 'inf.seen': '1'}
        self.inside, self.calm, self.other, self.login, self.takes, self.colour = True, True, False, False, True, (200, 100, 50)

        def path(name):
            for start, real in (('special://profile/', self.root / 'profile'), ('special://home/', self.root / 'home'), ('special://skin/', SKIN)):
                if name.startswith(start):
                    return str(real / name[len(start):])
            return name

        def run(command):
            self.ran.append(command)
            if found := re.fullmatch(r'Skin\.SetString\((\w+),(.*)\)', command):
                self.strings[found[1]] = found[2]
            elif found := re.fullmatch(r'Skin\.Reset\((\w+)\)', command):
                self.strings.pop(found[1], None)
            elif found := re.fullmatch(r'TakeScreenshot\((.*)\)', command):
                self.shots.append(self.home.get('inf.shot'))
                if self.takes:
                    from PIL import Image
                    os.makedirs(os.path.dirname(path(found[1])), exist_ok=True)
                    Image.new('RGB', (2560, 1440), self.colour).save(path(found[1]), 'JPEG', quality=95)
                if self.takes == 'and somebody presses a key':
                    self.calm = False
        self.shots = []

        def answers(question):
            if 'StudioResumeFirst' in question:
                return self.other
            if 'HasLoginScreen' in question:
                return self.login
            self.assertIn('System.HasActiveModalDialog', question)
            return self.calm
        said = {'System.AddonVersion(skin.povil.onyx)': lambda: '5.0.6', 'Skin.String(HomeWas)': lambda: self.strings.get('HomeWas', '')}
        self.window = types.SimpleNamespace(getProperty=lambda name: self.home.get(name, ''), setProperty=self.home.__setitem__, clearProperty=lambda name: self.home.pop(name, None))
        monitor = types.SimpleNamespace(abortRequested=lambda: False, waitForAbort=lambda seconds: False)
        modules = {'xbmc': types.SimpleNamespace(Monitor=lambda: monitor, LOGINFO=1, LOGWARNING=2, log=lambda text, level=1: self.log.append(text), executebuiltin=run, getCondVisibility=answers,
                                                 getInfoLabel=lambda question: said[question](), getGlobalIdleTime=lambda: 1000),
                   'xbmcgui': types.SimpleNamespace(Window=lambda number: self.window), 'ask62': types.SimpleNamespace(late=[]),
                   'xbmcvfs': types.SimpleNamespace(translatePath=path, exists=lambda name: self.inside if name.endswith('povil-inside.json') else os.path.exists(path(name)))}
        slept, clock, ahead = time.sleep, time.time, [0]

        def sleep(seconds):                                 # (nobody waits here: the clock runs)
            ahead[0] += seconds
            slept(.001)
        for change in (mock.patch.dict(sys.modules, modules), mock.patch.object(sys, 'dont_write_bytecode', True), mock.patch.object(sys, 'argv', ['wake12.py']),
                       mock.patch.object(time, 'sleep', sleep), mock.patch.object(time, 'time', lambda: clock() + ahead[0])):
            change.start()
            self.addCleanup(change.stop)
        spec = importlib.util.spec_from_file_location('wake12_camera', SKIN / 'scripts/wake12.py')
        self.sut = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.sut)
        self.kept, self.first = Path(path(self.sut.WAS)), Path(path(self.sut.FIRST_SEEN))
        self.own = b"\xff\xd8\xff\xe0 the build's own first picture \xff\xd9"
        self.first.write_bytes(self.own)
        self.posters, self.stuck = [], False                 # (what Kodi was asked to fetch; a net that does not answer)

        def fetch(where):
            self.posters.append(where)
            if self.stuck:
                self.stuck.wait(20)
            return types.SimpleNamespace(close=lambda: None)
        modules['xbmcvfs'].File = fetch
        self.row = [types.SimpleNamespace(getLabel=lambda k=k: 'film %d' % k, getArt=lambda kind, k=k: 'https://pictures/%s%d.jpg' % (kind, k)) for k in range(9)]

    def takes_one(self, row=None):
        self.shots.clear()
        self.sut.camera(self.window, self.row if row is None else row)
        self.assertNotIn('inf.shot', self.home, 'the clock is there again, and the big name falls')
        return len(self.shots)

    def test_the_home_is_kept_for_the_next_start(self):
        from PIL import Image, ImageChops
        self.assertEqual(self.takes_one(), 1)
        self.assertEqual(self.shots, ['2'], 'without the clock and the mouse')
        self.assertEqual({k for k in range(9) if any('poster%d.' % k in x for x in self.posters)}, set(range(9)), 'everybody on the wall has their poster')
        key = self.strings['HomeWas']
        self.assertRegex(key, '^[0-9a-f]{8}$')
        self.assertEqual([self.sut.noted(self.sut.WAS), self.sut.noted(self.sut.FIRST_SEEN)], ['home ' + key] * 2, 'each says what it shows')
        with Image.open(self.kept) as kept, Image.open(self.first) as first:
            self.assertEqual((kept.size, first.size), ((1920, 1080), (1920, 1080)), 'no wider than the screen is')
            for seen, was in zip(kept.getpixel((960, 700)), self.colour):
                self.assertAlmostEqual(seen, was * .72, delta=5)
            words = ImageChops.difference(kept.convert('L'), first.convert('L')).point(lambda v: 255 if v > 40 else 0).getbbox()
        self.assertIsNotNone(words, 'Kodi shows it before there is a clock: it says that it takes a moment')
        self.assertTrue(100 < words[0] < words[2] < 400 and 20 < words[1] < words[3] < 90, words)
        self.assertEqual(sorted(x.name for x in self.kept.parent.iterdir()), ['home.jpg'], 'nothing else is left')
        self.assertEqual(self.takes_one(), 0, 'the same home is taken once')
        self.first.write_bytes(self.own)                    # (somebody has put the build's own back)
        self.assertEqual((self.takes_one(), self.sut.noted(self.sut.FIRST_SEEN)), (0, 'home ' + key))

    def test_a_device_that_lost_its_power(self):
        """The name of a new file is on the disk, and half of what is in it. What it shows stands in its first half: it stayed for as long as the films did."""
        for name, again in (('first', 0), ('kept', 1)):
            for left in (.5, 0):
                with self.subTest(name, left=left):
                    self.takes_one()
                    path = getattr(self, name)
                    whole = path.read_bytes()
                    path.write_bytes(whole[:int(len(whole) * left)])
                    self.assertEqual(self.takes_one(), again)
                    self.assertTrue(all(self.sut.finished(x) for x in (self.kept, self.first)))
                    self.assertEqual({self.sut.noted(x) for x in (self.sut.WAS, self.sut.FIRST_SEEN)}, {'home ' + self.strings['HomeWas']})
        self.first.write_bytes(self.first.read_bytes()[:9000])
        self.other = True
        self.takes_one()
        self.assertFalse(self.first.exists(), 'half of ours is ours too')

    def test_somebody_goes_back_to_kodi_21(self):
        """A copy of the settings that was made in the Kodi 22 app says that there is a picture, and nobody there would ever take a new one."""
        self.takes_one()
        self.first.write_bytes(self.own)
        self.inside = False
        self.assertEqual(self.takes_one(), 0)
        self.assertEqual((self.strings, self.kept.exists(), self.first.read_bytes()), ({}, False, self.own))

    def test_another_skin_was_here(self):
        """It has put the build's own first picture back. When ours comes again its films came behind Kodi's question, and nobody says who they are: the picture that is kept goes back
        to where Kodi begins with it, a little later."""
        self.takes_one()
        key, begun = self.strings['HomeWas'], time.time()
        self.first.write_bytes(self.own)
        self.assertEqual(self.takes_one([]), 0)
        self.assertEqual(self.sut.noted(self.sut.FIRST_SEEN), 'home ' + key)
        self.assertGreater(time.time() - begun, 8, 'the living home comes first')
        with mock.patch.object(self.sut, 'hang') as again:
            self.takes_one([])
        again.assert_not_called()
        whole = self.kept.read_bytes()
        for why in ('half of it', 'of another home', 'who is watching comes first', 'there is none'):
            with self.subTest(why):
                self.first.write_bytes(self.own)
                self.kept.write_bytes(whole[:9000] if why == 'half of it' else whole)
                self.strings['HomeWas'], self.login = 'ffffffff' if why == 'of another home' else key, why == 'who is watching comes first'
                if why == 'there is none':
                    self.kept.unlink()
                self.assertEqual((self.takes_one([]), self.first.read_bytes()), (0, self.own))

    def test_when_it_is_taken_anew(self):
        self.takes_one()
        key = self.strings['HomeWas']
        self.assertEqual(self.takes_one(self.row[1:]), 1, 'other films')
        self.assertNotEqual(self.strings['HomeWas'], key)
        self.assertEqual((self.takes_one(), self.takes_one()), (1, 0))
        settings = self.kept.parent / 'settings.xml'
        settings.write_text('<settings><setting id="onyx2sound">true</setting></settings>', encoding='utf-8')
        self.assertEqual(self.takes_one(), 0, 'nothing that is seen')
        settings.write_text('<settings><setting id="povilhidetab_kids">true</setting></settings>', encoding='utf-8')
        self.assertEqual(self.takes_one(), 1, 'a tab is gone')
        before = time.time() - 4 * 86400
        os.utime(self.kept, (before, before))
        self.assertEqual(self.takes_one(), 1, 'older than three days: what is told of the films has changed')
        self.kept.unlink()
        self.assertEqual(self.takes_one(), 1, 'it is gone')
        self.sut.figures[:] = ['movie0\nmovie1', 'movie0']
        self.assertEqual((self.takes_one(), self.takes_one()), (1, 0), 'a film that was new stands there as a giant now')

    def test_not_everybody_has_one(self):
        self.inside = False
        self.takes_one()
        self.assertEqual((self.ran, self.first.read_bytes()), ([], self.own), 'elsewhere nothing changes')
        self.inside = True
        for change, back in (((self, 'other', True), (self, 'other', False)), (('tab', 'continue'), ('tab', 'movies'))):
            with self.subTest(change[1]):
                self.takes_one()
                self.assertTrue(self.kept.exists() and self.strings)
                for what in (change, back):
                    if what[0] == 'tab':
                        self.home['povil.tab'] = what[1]
                    else:
                        setattr(*what)
                    if what is change:
                        self.assertEqual(self.takes_one(), 0)
                        self.assertEqual((self.kept.exists(), self.first.exists(), self.strings), (False, False, {}), 'whoever begins elsewhere is not shown the films first')
        self.takes_one()                                    # (their first row is not made ahead: nobody knows it)
        self.other = True
        self.takes_one([])
        self.assertEqual((self.kept.exists(), self.first.exists(), self.strings), (False, False, {}))
        self.first.write_bytes(self.own)
        self.takes_one()
        self.assertEqual(self.first.read_bytes(), self.own, 'only what is ours is taken away')

    def test_kodi_begins_with_who_is_watching(self):
        """Then nobody's home is the first thing that is seen. The profile keeps its picture: it stands in the window before its home."""
        for row in (None, []):
            self.login = False
            self.takes_one()
            self.assertTrue(self.first.exists())
            self.login = True
            self.assertEqual(self.takes_one(row), 0)
            self.assertEqual((self.kept.exists(), self.first.exists()), (True, False))
        self.first.write_bytes(self.own)
        self.takes_one()
        self.assertEqual(self.first.read_bytes(), self.own)

    def test_a_picture_of_something_else_is_not_kept(self):
        for what in ('somebody was quicker', 'Kodi takes none', 'a key while it is taken'):
            with self.subTest(what):
                self.calm, self.takes = what != 'somebody was quicker', {'Kodi takes none': False, 'a key while it is taken': 'and somebody presses a key'}.get(what, True)
                self.takes_one()
                self.assertEqual((self.kept.exists(), self.strings, self.first.read_bytes()), (False, {}, self.own))
                self.assertEqual(list(self.kept.parent.glob('*')) if self.kept.parent.exists() else [], [])

    def test_somebody_is_quicker(self):
        """A key was pressed: there will be no picture, and the big name does not wait for one."""
        del self.home['inf.seen']                           # (the opening was cut short)
        self.sut.xbmc.getGlobalIdleTime = lambda: 0
        begun = time.time()
        self.assertEqual((self.takes_one(), self.posters), (0, []))
        self.assertLess(time.time() - begun, 2)

    def test_a_net_that_does_not_answer(self):
        """An empty place on the wall would be seen at every start: no picture this time, and the big name does not wait for it."""
        self.stuck = threading.Event()
        self.addCleanup(self.stuck.set)
        self.assertEqual(self.takes_one(), 0)
        self.assertEqual((self.kept.exists(), self.strings), (False, {}))

    def test_kodi_closes_meanwhile(self):
        """Kodi waits for every thread of a script: this one may take seconds to look at the home, and none when nobody will see it."""
        self.sut.ear = types.SimpleNamespace(abortRequested=lambda: True)
        begun = time.monotonic()
        self.assertEqual(self.takes_one(), 0)
        self.assertLess(time.monotonic() - begun, 1)
        self.assertEqual((self.kept.exists(), self.strings, self.first.read_bytes()), (False, {}, self.own))

    def test_a_disk_that_is_full(self):
        def full(*what, **how):
            raise OSError(28, 'No space left on device')
        for what, name in ((self.sut, 'hang'), (os, 'fsync')):
            with self.subTest(name), mock.patch.object(what, name, full):
                self.log.clear()
                self.sut.safely(self.sut.camera, self.window, self.row)
                self.assertEqual((self.strings, self.first.read_bytes(), 'inf.shot' in self.home), ({}, self.own, False))
                self.assertRegex(' '.join(self.log), 'camera.*No space')
                self.assertEqual(list(self.kept.parent.iterdir()), [], 'and nothing takes the rest of it')

    def test_it_waits_for_the_opening(self):
        """At the first start of all the letters fall: they are not in the picture."""
        del self.home['inf.seen']
        looked = []
        get = self.window.getProperty

        def look(name):
            if name == 'inf.seen':
                looked.append(name)
                if len(looked) == 5:
                    self.home['inf.seen'] = '1'
                    self.assertEqual(self.shots, [])
            return get(name)
        self.window.getProperty = look
        self.assertEqual(self.takes_one(), 1)
        self.assertGreaterEqual(len(looked), 5)


class WhatStandsOutside(unittest.TestCase):
    """Texts far outside the screen are there for the skin's scripts and conditions. Kodi makes every letter of a text to know how wide it is, unless the text has no font."""

    def test_it_has_no_font(self):
        seen = 0
        for path in sorted(XML.glob('*.xml')):
            for c in E.parse(path).getroot().iter('control'):
                left, width = c.findtext('left') or '', c.findtext('width') or '0'
                if c.get('type') in ('label', 'textbox') and re.fullmatch(r'-\d{4,}', left) and width.isdigit() and int(left) + int(width) <= -900:
                    self.assertIsNotNone(c.find('font'), (path.name, c.get('id')))
                    self.assertFalse(c.findtext('font'), (path.name, c.get('id'), 'a name nobody knows would be the common font'))
                    seen += 1
        self.assertGreater(seen, 150)

    def test_what_the_scripts_read_is_still_said(self):
        home = {c.get('id'): c for c in E.parse(XML / 'Home.xml').getroot().iter('control') if c.get('id')}
        for number in ('871011', '9809', '9811', '9817', '7760', '7770'):
            self.assertTrue(home[number].findtext('label') or home[number].findtext('text') or home[number].find('label') is not None, number)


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

    def opens_after(self, android, app, asks, seconds=400):
        """After how many seconds the welcome opens (None: not at all). asks: {second: what the Wizard says from then on}."""
        now, home, opened = [0.0], {'inf.seen': '1'}, []
        said = {'System.Platform.Android': android, 'Window.IsActive(home) + !System.HasActiveModalDialog': True}

        def wait(seconds_):
            now[0] += seconds_
            home.update({'povil.asks': word for at, word in asks.items() if at <= now[0]})
            return now[0] > seconds
        module = self.hello(*([self.APP] if app else []))
        module.l = types.SimpleNamespace(vis=lambda question: said.get(question, False), p=lambda name: home.get(name, ''), setp=home.__setitem__, get=lambda what: 'x', hold=lambda on: None,
                                         call=lambda what: None, u=types.SimpleNamespace(allowed=lambda: True, same=lambda: True, tr=lambda path: path,
                                                                                         mon=types.SimpleNamespace(waitForAbort=wait), home=types.SimpleNamespace(clearProperty=lambda name: home.pop(name, None))))
        module.xbmc = types.SimpleNamespace(sleep=lambda ms: None)
        module.threading = types.SimpleNamespace(Thread=lambda **k: types.SimpleNamespace(start=lambda: None))
        module.Hello = lambda *a: types.SimpleNamespace(doModal=lambda: opened.append(now[0]), old=False, new=False, end=False)
        module.main()
        self.assertNotIn('living.hello', home)
        return opened[0] if opened else None

    def test_the_wizard_asks_first_whether_to_bring_what_the_old_build_has(self):
        self.assertLess(self.opens_after(False, False, {}), 5)                      # Kodi 21, and a computer: nobody is waited for
        self.assertLess(self.opens_after(False, True, {}), 5)
        self.assertLess(self.opens_after(True, False, {}), 5)
        self.assertLess(self.opens_after(True, True, {0: '0'}), 5)                  # the app on Android: there is nothing to ask
        self.assertTrue(9 <= self.opens_after(True, True, {9: '0'}) < 14)           # (it came to say so after nine seconds)
        self.assertTrue(28 <= self.opens_after(True, True, {}) < 36)                # (it never came)
        self.assertTrue(300 <= self.opens_after(True, True, {3: '1', 300: '0'}) < 305)
        self.assertIsNone(self.opens_after(True, True, {3: '1'}))                   # (the things came, and Kodi opens anew with them)

    def test_somebody_new_is_not_told_of_a_look_they_never_had(self):
        hello = self.hello()
        new = (hello.FIRST,) + hello.PAGES[1:-1] + (hello.LAST,)
        self.assertEqual(len(new), len(hello.PAGES), 'its last page is known by its number')
        self.assertIn('לעיצוב הקודם', hello.PAGES[-1][3])
        for page in new:
            self.assertNotIn('הקודם', page[3])
        self.assertIn('ברוכים הבאים', new[0][3])


class SmallThings(unittest.TestCase):
    def test_a_perfect_subtitle_shows_five_whole_stars(self):
        """Kodi's own list: the number goes from 0 to 5, our pictures from 0 to 10 half stars."""
        stars = next(v for v in E.parse(SKIN / 'xml/Includes_Variables.xml').getroot().iter('variable') if v.get('name') == 'SubsStars')
        said = {re.fullmatch(r'String\.IsEqual\(ListItem\.ActualIcon,(\d)\)', v.get('condition'))[1]: v.text for v in stars}
        self.assertEqual(said, {str(n): 'badges/rating%d.png' % (2 * n) for n in range(6)})
        window = (SKIN / 'xml/DialogSubtitles.xml').read_text('utf-8')
        self.assertEqual((window.count('$VAR[SubsStars]'), window.count('badges/rating')), (4, 0))

    def test_the_clock_does_not_come_the_moment_a_film_ends(self):
        """Nobody has pressed a key for two hours then: it counts from when the home came back too."""
        timer = next(t for t in E.parse(SKIN / 'xml/Timers.xml').getroot().iter('timer') if t.findtext('name') == 'living_gallery')
        self.assertIn('System.IdleTime(150)', timer.findtext('start'))
        self.assertIn('Integer.IsGreater(Skin.TimerElapsedSecs(home_widgets),149)', timer.findtext('start').split(' + '))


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
        self.busy, self.stands = False, True                # (Kodi's main thread is in the middle of a picture; the first row stands at its first film)

        def run(command):
            self.ran.append(command)
            if found := re.fullmatch(r'SetProperty\(([\w.]+),(.*),home\)', command):
                if not self.busy:
                    self.home[found[1]] = found[2]
        window = types.SimpleNamespace(getProperty=lambda name: self.home.get(name, ''), setProperty=self.home.__setitem__, clearProperty=lambda name: self.home.pop(name, None))
        xbmc = types.SimpleNamespace(Monitor=lambda: monitor, LOGWARNING=2, log=lambda text, level=1: self.log.append(text), executebuiltin=run, playSFX=lambda name: self.ran.append('sound'),
                                     getSkinDir=lambda: self.skin, getCondVisibility=lambda question: self.answers(question), getInfoLabel=lambda question: '')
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

    def answers(self, question):
        if question == 'Window.IsActive(loginscreen)':
            return self.login
        return 'NumItems' in question and ('Window.IsActive(home)' in question) == self.stands      # (the row stands as it will; or it is there and has to be moved)

    def prepare(self, then=None, still=None):
        """first_row.py's own (it listens while it waits)."""
        then(self.titles)
        while still and still():
            self.modules['xbmc'].Monitor().waitForAbort(.005)
        self.home['povil.rows.last'] = '1798326000.5'       # (pov_list_snapshot.stamp)
        return True

    def script(self):
        spec = importlib.util.spec_from_file_location('wake12_for_tests', SKIN / 'scripts/wake12.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.WHEN = {}
        self.dropped = []
        module.noted, module.drop = lambda name: 'home 0123abcd, half of it', self.dropped.append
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
        beats = [k for k, x in enumerate(self.ran) if isinstance(x, str) and x.startswith('SetProperty(inf.beat.OnyxFree,')]
        self.assertEqual(self.ran.count('Dialog.Close(1186,true)'), 1)
        self.assertEqual(sum(k < self.ran.index('Dialog.Close(1186,true)') for k in beats), 2, "Kodi's other services begin when the row is there and has been drawn")

    def test_the_row_was_asked_for_before_it_lay_ready(self):
        """A device that was busy (28 Dec 2026, a PC that was doing other things): the first row was answered by POV itself, and the script that is awake for the home waited for the question
        for half a minute. Nobody stepped out of the poster all that time."""
        for late in (False, True):                          # (it stands in first_row.prepare; it has not even come to it)
            with self.subTest(late=late):
                self.setUp()
                asked, ended = [], threading.Event()

                def prepare(then=None, still=None):
                    asked.append(1)
                    then(self.titles)
                    ended.wait(10)
                    return False
                self.row.prepare, self.row.give_up = prepare, ended.set
                self.kodi_opens_the_home()
                self.home.update({'inf.was': '1', 'inf.seen': '1', 'povil.rows.last': '1798326000.5'})
                script = self.script

                def slowly():
                    module = script()
                    if late:
                        module.over.append(True)
                    return module
                self.script = slowly
                begun = time.time()
                with self.running():
                    self.until(lambda: 'five' in self.ran and 'inf.was' not in self.home)
                self.assertLess(time.time() - begun, 5)
                self.assertEqual(asked, [] if late else [1])
                self.script = script

    def test_the_camera_is_told_who_stands_there(self):
        """(What Kodi shows first at the next start is taken anew when the films are others: the script asks once more for its helpers, without films, and had forgotten them by then.)"""
        script, shown = self.script, []

        def with_camera():
            module = script()
            module.camera = lambda home, row, helpers: shown.append((list(row), len(helpers)))
            return module
        self.script = with_camera
        self.kodi_opens_the_home()
        with self.running():
            self.until(lambda: shown)
        self.assertEqual(shown, [(list(self.titles), 1)])
        self.assertGreater(len(self.titles), 5)
        shown.clear()                                       # the row came another way (whoever begins with "continue watching", too): it still looks whether a picture may be there
        self.row.prepare = lambda then: then(self.titles)
        self.kodi_opens_the_home()
        with self.running():
            self.until(lambda: shown)
        self.assertEqual(shown, [([], 1)])

    def test_the_other_services_wait_until_the_home_is_drawn(self):
        """Kodi's main thread makes every letter of the home for its first pictures: a dozen services that wake up in that moment made it take twice as long."""
        self.kodi_opens_the_home()
        self.busy, close = True, 'Dialog.Close(1186,true)'
        with self.running():
            says = 'SetProperty(inf.beat.OnyxFree,'
            self.until(lambda: any(isinstance(x, str) and x.startswith(says) for x in self.ran))
            time.sleep(.1)
            self.assertNotIn(close, self.ran, 'it is still drawing')
            self.home['inf.beat.OnyxFree'] = next(x for x in self.ran if isinstance(x, str) and x.startswith(says))[len(says):-6]
            self.busy = False
            self.until(lambda: close in self.ran)

    def test_two_wait_for_the_same_picture(self):
        """Kodi does everything that it was told before it draws again. The one that lets the services go and the one that turns the lights up wait at the same time: with one word between them
        the first never saw its own, and the services came five seconds late."""
        self.kodi_opens_the_home()
        with self.running() as awake:
            self.until(lambda: 'five' in self.ran)
        self.busy, took = True, {}

        def wait(name):
            begun = time.time()
            awake.beat(types.SimpleNamespace(getProperty=lambda key: self.home.get(key, '')))
            took[name] = time.time() - begun
        self.ran.clear()
        both = [threading.Thread(target=wait, args=(name,), name=name) for name in ('OnyxFree', 'OnyxDoor')]
        for one in both:
            one.start()
        self.until(lambda: len(self.ran) == 2)
        for said in self.ran:
            name, value = re.fullmatch(r'SetProperty\(([\w.]+),(.*),home\)', said).groups()
            self.home[name] = value
        for one in both:
            one.join(10)
        self.assertLess(max(took.values()), 2)

    def test_somebody_goes_into_the_row_at_once(self):
        """What hangs there looks like a home that is ready: whoever has pressed a key wants to see the living one."""
        self.kodi_opens_the_home()
        self.home.update({'inf.was': '1', 'inf.seen': '1'})
        self.stands, answers, pressed = False, self.answers, []
        self.answers = lambda question: bool(pressed) if 'Control.HasFocus(5011) |' in question else answers(question)
        with self.running():
            time.sleep(.3)
            self.assertEqual(self.home['inf.was'], '1')
            pressed.append('down')
            self.until(lambda: 'inf.was' not in self.home)

    def test_the_lights_go_up_when_the_row_stands(self):
        """The home as it was hangs in front of the living one. That one's first row comes from its other end, and is taken to its first film at once."""
        self.kodi_opens_the_home()
        self.home.update({'inf.was': '1', 'inf.seen': '1'})
        self.stands = False
        with self.running() as script:
            self.until(lambda: 'Skin.TimerStart(povil_rtl_5011)' in self.ran)
            self.assertEqual(self.home['inf.was'], '1')
            script.MOVE, at, self.stands = .6, time.monotonic(), True
            self.until(lambda: 'inf.was' not in self.home)
        self.assertGreater(time.monotonic() - at, .55, 'the wall is still on its way from the last film to the first, and both would be seen')
        self.assertIn('CancelAlarm(inf.was,silent)', self.ran)
        self.assertNotIn('sound', self.ran, 'there is no opening then')
        self.assertNotIn('Skin.TimerStart(povil_chips_movies)', self.ran, 'on a television the buttons are not seen at a start')

    def test_a_key_while_the_wall_is_on_its_way(self):
        self.kodi_opens_the_home()
        self.home.update({'inf.was': '1', 'inf.seen': '1'})
        self.stands, answers, pressed = False, self.answers, []
        self.answers = lambda question: bool(pressed) if question.startswith('Window.IsActive(home) + [Control.HasFocus(5011) |') else answers(question)
        with self.running() as script:
            script.MOVE = 60
            self.until(lambda: 'Skin.TimerStart(povil_rtl_5011)' in self.ran)
            self.stands = True
            time.sleep(.3)
            self.assertEqual(self.home['inf.was'], '1')
            pressed.append('down')
            self.until(lambda: 'inf.was' not in self.home)

    def test_the_buttons_of_a_phone_begin_at_their_beginning(self):
        """There they are seen at once, and the skin's timer that takes them there is asked twice a second: their other end was seen for a moment."""
        when = timer('povil_chips_movies').findtext('start').strip()
        self.assertNotIn(' | ', when, 'one more condition can be put before it')
        self.assertIn("CHIPS = %r" % ('String.IsEqual(Skin.String(Wide5),b) + ' + when), (SKIN / 'scripts/wake12.py').read_text(encoding='utf-8'), 'the awake script goes by the same')
        self.kodi_opens_the_home()
        self.home.update({'inf.was': '1', 'inf.seen': '1'})
        self.stands, answers = False, self.answers
        self.answers = lambda question: question.startswith('String.IsEqual(Skin.String(Wide5),b) + ') or answers(question)
        with self.running():
            self.until(lambda: 'Skin.TimerStart(povil_rtl_5011)' in self.ran)
            self.stands = True
            self.until(lambda: 'inf.was' not in self.home)
        self.assertEqual(self.ran.count('Skin.TimerStart(povil_chips_movies)'), 1)

    def test_the_lights_go_up_when_the_row_came_another_way(self):
        """The row was not the awake script's: somebody changed the first row, or the films are new."""
        self.kodi_opens_the_home()
        self.home.update({'inf.was': '1', 'inf.seen': '1', 'povil.rows.last': '1798326000.5'})
        self.row.prepare = lambda *who: False
        with self.running():
            self.until(lambda: 'inf.was' not in self.home)
            self.until(lambda: 'five' in self.ran)
        self.assertIn('Dialog.Close(1186,true)', self.ran)

    def test_at_who_is_watching(self):
        self.login = True
        with self.running('login_warm.py'):
            self.until(lambda: 'warm' in self.ran and ('early', 10) in self.ran)
            self.assertNotIn('five', self.ran, 'nobody was chosen yet')
            self.assertEqual(self.modules['ask62'].late, [], 'somebody may leave before Python was awake: here it asks')
            self.assertTrue(self.home['inf.early'])
            self.assertEqual(self.dropped, ['special://home/media/splash.jpg'], 'Kodi begins with the faces from now on, not with a home of one of them')
            self.login = False
            self.kodi_opens_the_home()
            self.until(lambda: 'five' in self.ran and 'deep' in self.ran)
        self.assertNotIn('Dialog.Close(1186,true)', self.ran, 'nobody was held back: the services began with the choice')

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
            self.assertNotIn('Dialog.Close(1186,true)', self.ran, 'the row is not there yet')
            self.home['povil.rows.last'] = '1798326000.5'
            self.until(lambda: 'Dialog.Close(1186,true)' in self.ran)
        self.assertNotIn('inf.voice', self.home, "the skin's timers end the opening")

    def test_the_window_that_holds_the_services_back(self):
        """It goes when the awake script says so, by itself after six seconds, and at once when nobody is awake and the row is there. Kodi asks the skin's timers nothing as long as
        it is open, and only twice a second after that: so it takes the row to its first film as it goes."""
        window = E.parse(XML / 'Custom_1186_First.xml').getroot()
        says = lambda what: [(e.get('condition'), e.text) for e in window.findall(what)]
        self.assertIn((None, 'AlarmClock(povil.hold,Dialog.Close(1186,true),00:06,silent)'), says('onload'))
        self.assertIn(('!String.IsEmpty(Window(home).Property(povil.rows.last)) + String.IsEmpty(Window(home).Property(inf.voice))', 'Dialog.Close(1186,true)'), says('onload'))
        when = timer('povil_rtl_5011').findtext('start').strip()
        self.assertIn((when, 'Skin.TimerStart(povil_rtl_5011)'), says('onunload'))
        self.assertIn("TURN = %r" % when, (SKIN / 'scripts/wake12.py').read_text(encoding='utf-8'), 'the awake script goes by the same')
        opens = [e.text for e in E.parse(XML / 'Startup.xml').getroot().findall('onload') if 'povil.hold' in e.text]
        self.assertEqual(opens, ['SetProperty(povil.hold,awake,home)'], 'no number: a Wizard that finds one closes that window with the answer of the row')

    def test_a_living_script_that_cannot_be_read(self):
        sys.modules['five5'] = None
        self.kodi_opens_the_home()
        with self.running():
            self.until(lambda: 'RunScript(special://skin/scripts/five5.py)' in self.ran)


if __name__ == '__main__':
    unittest.main()
