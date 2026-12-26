"""The skin under a finger, and on the wide screen of a phone.
After every tap Kodi takes the focus away from whatever had it, and a window that comes back with nobody having it gives it to
its default control. That is how Back, once a trailer had filled the screen in Series, ended at the first film of Movies (25 Dec
2026). The home's own answer is written in its XML and in the clocks; here both are read and played through by a small Kodi.
What each test keeps was seen on a real Kodi 21 screen first.
"""
import ast
import importlib.util
import re
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock
from onyx_looks import of_the_look_before

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / 'skin.povil.onyx'
WINDOWS = SKIN / 'resources/skins/Default/1080i'
SWIPES = {'up': '8691', 'down': '8692', 'left': '8693', 'right': '8694'}
BACK, SCREEN, PICTURE = '8695', '8611', '8610'
SCENE = {'Control.IsVisible(870096)', 'Control.IsVisible(870093)'}      # one film fills the window
ALONE = 'povil_trailer_alone'                                           # its trailer has the whole screen
bytecode = mock.patch.object(sys, 'dont_write_bytecode', True)


def setUpModule():
    bytecode.start()


def tearDownModule():
    bytecode.stop()


def script(name, **stand_ins):
    spec = importlib.util.spec_from_file_location(name + '_under_a_finger', SKIN / ('scripts/%s.py' % name))
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, stand_ins), mock.patch.object(sys, 'path', [str(SKIN / 'scripts')] + sys.path):
        spec.loader.exec_module(module)
    return module


def place(control):
    x, y, w, h = (float(control.findtext(k) or 0) for k in ('left', 'top', 'width', 'height'))
    return x, y, x + w, y + h


class Phone:
    """As much of Kodi as matters here: who has the focus, what the home remembers, and the clocks, one look after the other."""
    home = ET.parse(SKIN / 'xml/Home.xml').getroot()
    include = ET.parse(SKIN / 'xml/Includes_POVIL_Home.xml').getroot()
    clocks = [t for t in ET.parse(SKIN / 'xml/Timers.xml').getroot().iter('timer') if (t.findtext('name') or '').startswith('living_')]
    ids = {c.get('id'): c for c in home.iter('control') if c.get('id')}
    tabs = [{p.get('name'): p.get('value') for p in i.findall('param')}['id'] for i in ids['9000'].findall('include')]

    def __init__(self, tab='tv', row='5021', seen=()):
        self.focus, self.said, self.ticking, self.profile, self.did = '', {}, set(), 'me', []
        self.row, self.seen, self.window, self.gone = row, set(seen), 'home', set()
        self.tab = {'movies': '9600', 'tv': '9617', 'kids': '9685'}[tab]
        self.said['povil.tab'] = tab

    # ---- what the skin asks

    def told(self, what):
        what = what.strip()
        m = re.fullmatch(r'Window\(home\)\.Property\(([\w.]+)\)', what)
        if m:
            return self.said.get(m[1], '')
        return {'System.CurrentControlId': self.focus, 'System.ProfileName': self.profile}.get(what, what)

    def one(self, what):
        m = re.fullmatch(r'String\.IsEmpty\((.+)\)', what)
        if m:
            return self.told(m[1]) == ''
        m = re.fullmatch(r'String\.IsEqual\((.+),([^,]+)\)', what)
        if m:
            return self.told(m[1]) == self.told(m[2])
        m = re.fullmatch(r'Skin\.TimerIsRunning\((\w+)\)', what)
        if m:
            return m[1] in self.ticking
        m = re.fullmatch(r'Window\.IsActive\((\w+)\)', what)
        if m:
            return m[1] == self.window
        return what == 'true' or what in self.seen or what == 'Control.HasFocus(%s)' % self.focus

    def holds(self, condition):
        if not condition:
            return True
        words = re.sub(r'!?[A-Za-z][\w.]*(?:\((?:[^()]|\([^()]*\))*\))?(?:\.\w+(?:\([^()]*\))?)*',
                       lambda m: ('(not %s)' if m[0].startswith('!') else '%s') % self.one(m[0].lstrip('!')), condition)
        words = words.replace('![', ' not [').replace('[', '(').replace(']', ')').replace('+', ' and ').replace('|', ' or ')
        assert re.fullmatch(r'(?:[\s()]|True|False|and|or|not)+', words), condition
        return eval(words)

    def spelled(self, text):
        text = text.replace('$VAR[LvCur]', self.row)
        if '$VAR[HomePlace]' in text:
            values = next(v for v in self.include.iter('variable') if v.get('name') == 'HomePlace').findall('value')
            text = text.replace('$VAR[HomePlace]', next(v.text for v in values if self.holds(v.get('condition'))))
        return re.sub(r'\$(?:ESC)?INFO\[([^\[\]]+)\]', lambda m: self.told(m[1]), text)

    # ---- and what it does (Kodi asks for all the conditions first, and does what is left after that)

    def do(self, nodes):
        for text in [n.text for n in nodes if self.holds(n.get('condition'))]:
            text = self.spelled(text)
            m = re.fullmatch(r'(SetFocus|SetProperty|ClearProperty)\((.*)\)', text)
            if not m:
                self.did.append(text)
            elif m[1] == 'SetFocus':
                self.go(m[2])
            elif m[1] == 'SetProperty':
                key, value, where = m[2].split(',')
                assert where == 'home', text
                self.said[key] = value
            else:
                self.said.pop(m[2].split(',')[0], None)

    def go(self, i):
        control = self.ids.get(i)
        if i in self.gone or i not in self.tabs and control is None or not i:
            return          # Kodi says nothing: whoever had it keeps it
        self.focus = i
        if i in self.tabs:
            self.said.update({'povil.focus': i, 'povil.tab.id': i})
        elif i == '9000':
            self.go(next(t for t in reversed(self.tabs) if t not in self.gone))
        else:
            self.do(control.findall('onfocus'))
            if i == self.row:
                self.said['povil.focus'] = i

    def finger(self):
        """Lifted again: nothing has the focus any more."""
        self.focus = ''

    def opens(self):
        self.window = 'home'
        self.do(self.home.findall('onload'))
        self.go(self.home.findtext('defaultcontrol'))

    def look(self):
        """Every clock once, by its name; one that has been started ends at the next look, and may start again at the one after."""
        for t in sorted(self.clocks, key=lambda t: t.findtext('name')):
            name = t.findtext('name')
            if name in self.ticking:
                if self.holds(self.spelled(t.findtext('stop'))):
                    self.ticking.discard(name)
            elif self.holds(self.spelled(t.findtext('start') or 'x')):
                self.ticking.add(name)
                self.do(t.findall('onstart'))


class Places(unittest.TestCase):
    def series(self, **more):
        k = Phone('tv', **more)
        k.said.update({'povil.been': 'me'})
        k.go(k.tab)
        return k

    def test_back_after_a_trailer_stays_where_the_viewer_was(self):
        k = self.series()
        k.finger()
        k.window = 'fullscreenvideo'
        k.opens()
        self.assertEqual(k.focus, '9617', 'Series, and not the first film of Movies')

    def test_it_opens_on_the_first_tab_only_for_whoever_has_just_come(self):
        k = Phone()
        k.opens()
        self.assertEqual(k.focus, '9600')
        k = self.series()
        k.profile = 'somebody else'
        k.finger()
        k.opens()
        self.assertEqual((k.focus, k.said['povil.been']), ('9600', 'somebody else'))
        k = self.series()                       # the same one, through the screen of the profiles
        k.window = 'loginscreen'
        k.look()
        k.finger()
        k.opens()
        self.assertEqual(k.focus, '9600')

    def test_the_screen_of_the_profiles_has_no_line_of_ours(self):
        """The Wizard keeps every onload it finds there and adds it to the drawing, which brings it too: one more at every start."""
        for name in ('xml/LoginScreen.xml', 'resources/login/ProfileLogin.xml'):
            root = ET.parse(SKIN / name).getroot()
            self.assertEqual([a.text for a in root.iter('onload') if 'login_warm.py' not in a.text], [], name)

    def test_the_key_after_a_tap_means_what_it_means_with_a_remote(self):
        k = self.series()
        for _ in range(8):                      # one tap after the other: at every look of the clocks the focus is gone again
            k.finger()
            k.look()
            self.assertEqual(k.focus, '9617')

    def test_a_window_over_the_home_keeps_its_own_focus(self):
        k = self.series(seen={'System.HasActiveModalDialog'})
        k.finger()
        k.look()
        self.assertEqual(k.focus, '')

    def test_a_place_that_is_gone_does_not_hold_anybody(self):
        k = self.series()
        k.go('5021')
        k.gone = {'5021'}                       # the row has emptied
        k.finger()
        for _ in range(4):
            k.look()
        self.assertEqual(k.focus, '9617', 'the tab that is open')
        k.gone = {'5021', '9617'}
        k.finger()
        for _ in range(6):
            k.look()
        self.assertIn(k.focus, k.tabs, 'nor is that one there: any of them')

    def test_on_the_map_of_places_the_place_that_is_chosen(self):
        chosen = [c for c in Phone.ids['5301'].findall('onfocus')]
        self.assertIn('SetProperty(inf.here,5301,home)', [n.text for n in chosen])
        k = self.series()
        k.said.update({'inf.all': '1', 'inf.here': '5302'})
        k.finger()
        k.look()
        self.assertEqual(k.focus, '5302')

    def test_each_of_the_others_steps_aside_for_a_child(self):
        """The children's home has a clock of its own for this (povil's child mode)."""
        k = self.series(seen={'Skin.HasSetting(POVILChild)'})
        k.finger()
        k.look()
        self.assertEqual(k.focus, '')


class Swipes(unittest.TestCase):
    def swipe(self, way, seen=(), **said):
        k = Phone('tv', seen=seen)
        k.said.update({'povil.been': 'me'}, **said)
        k.go(k.tab if 'Control.IsVisible(870093)' in seen or not seen else '5021')
        if 'alone' in said:
            k.ticking.add(ALONE)
        k.finger()
        k.go(SWIPES[way])
        return k

    def test_the_map_of_a_finger_names_them(self):
        code = next(n.value.value for n in ast.parse((SKIN / 'scripts/onyx_tools.py').read_text(encoding='utf-8')).body
                    if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'TOUCH_KEYMAP_XML')
        self.assertEqual({s.get('direction'): s.text for s in ET.fromstring(code).iter('swipe')}, {w: 'SetFocus(%s)' % i for w, i in SWIPES.items()})
        for i in [*SWIPES.values(), BACK]:
            x0, y0, x1, y1 = place(Phone.ids[i])
            self.assertTrue(x1 < 0, 'nobody touches it by mistake')

    def rules(self, there, *args):
        """What the script writes for a finger, when this already lies in the viewer's own folder."""
        with tempfile.TemporaryDirectory() as root:
            path, said = Path(root) / 'keymaps/kodipovil_onyx_touch.xml', []
            if there is not None:
                path.parent.mkdir()
                path.write_text(there, encoding='utf-8')
            tools = script('onyx_tools', xbmc=types.SimpleNamespace(executebuiltin=said.append, log=lambda *a: None, LOGINFO=1, LOGWARNING=2, getCondVisibility=lambda c: False, getInfoLabel=lambda k: ''),
                           xbmcgui=types.SimpleNamespace(Dialog=lambda: None), xbmcvfs=types.SimpleNamespace(translatePath=lambda p: str(path)), xbmcaddon=types.SimpleNamespace())
            with mock.patch.object(sys, 'argv', ['onyx_tools.py', 'touchkeymap', *args]):
                tools.main()
            return path.read_text(encoding='utf-8'), said

    def test_a_child_swipes_as_before(self):
        """The children's home of the Wizard lies over ours, which is hidden with every button in it: there a swipe goes by its name, and the clock povil_swipe answers."""
        ways = lambda xml: {s.get('direction'): s.text for s in ET.fromstring(xml.encode('utf-8')).find('home').iter('swipe')}
        child, said = self.rules(None, 'child')
        self.assertEqual(ways(child), {'up': 'SetProperty(povil.swipe,down,home)', 'down': 'SetProperty(povil.swipe,up,home)',
                                       'left': 'SetProperty(povil.swipe,left,home)', 'right': 'SetProperty(povil.swipe,right,home)'},
                         'all four: Kodi reads the rules of the first profile before these, and what is not said here would still be SetFocus')
        clock = next(t for t in ET.parse(SKIN / 'xml/Timers.xml').getroot() if t.findtext('name') == 'povil_swipe')
        self.assertEqual([a.text for a in clock.findall('onstart') if 'povil.swipe),' in (a.get('condition') or '')], ['Action(Down)', 'Action(Up)', 'Action(Right)', 'Action(Left)'], 'the toys of the children stand side by side')
        self.assertEqual(said, ['Action(reloadkeymaps)'])
        grown, said = self.rules(child)
        self.assertEqual(ways(grown), {'up': 'SetFocus(8691)', 'down': 'SetFocus(8692)', 'left': 'SetFocus(8693)', 'right': 'SetFocus(8694)'})
        self.assertEqual(said, ['Action(reloadkeymaps)'], 'what was there was another viewer\'s')
        self.assertEqual(self.rules(grown), (grown, []), 'nothing to do')
        self.assertEqual(self.rules(child, 'child'), (child, []))

    def test_the_home_asks_for_the_rules_of_whoever_is_there(self):
        """Behind the screen of the profiles Kodi may open the home once with the settings of the viewer before."""
        loads = [(o.get('condition') or '', o.text) for o in ET.parse(SKIN / 'xml/Home.xml').getroot().findall('onload') if 'touch' in o.text]
        self.assertEqual(len(loads), 4)

        def opened(child, told):
            """The home opens: every condition is looked at first, then the actions come."""
            facts = {'System.Platform.Android': True, 'Skin.HasSetting(POVILChild)': child}

            def one(term):
                no, term = term.startswith('!'), term.lstrip('!')
                same = re.match(r'String\.IsEqual\(Window\(home\)\.Property\(povil\.touch\),(\w+)\)$', term)
                return (told[0] == same[1] if same else facts[term]) != no
            runs = []
            for condition, act in loads:                # (each line of a window's onload is looked at when its turn comes)
                if all(one(t) for t in condition.split(' + ')):
                    if act.startswith('SetProperty(povil.touch,'):
                        told[0] = act.split(',')[1]
                    else:
                        runs.append(act.rstrip(')').split('touchkeymap')[1])
            return runs
        told = ['']
        self.assertEqual([opened(False, told), opened(False, told), opened(True, told), opened(True, told), opened(False, told)], [[''], [], [',child'], [], ['']])
        clock = next(t for t in ET.parse(SKIN / 'xml/Timers.xml').getroot() if t.findtext('name') == 'living_place_0')
        self.assertIn('ClearProperty(povil.touch,home)', [a.text for a in clock.findall('onstart')], 'the next viewer has a folder of their own')

    def test_up_from_the_big_picture_uncovers_its_row(self):
        k = self.swipe('up', SCENE)
        self.assertEqual((k.focus, k.did), ('5021', []))

    def test_up_and_down_among_the_rows_are_the_arrows(self):
        rows = {'Control.IsVisible(870096)'}
        self.assertEqual([(k.focus, k.did) for k in (self.swipe('up', rows), self.swipe('down', rows))], [('5021', ['Action(Down)']), ('5021', ['Action(Up)'])])

    def test_down_from_the_big_picture_is_what_lies_above(self):
        k = self.swipe('down', SCENE)
        self.assertEqual((k.focus, k.did), ('9617', ['Action(Up)']))

    def test_to_a_side_goes_from_film_to_film(self):
        for way, step in (('left', 1), ('right', -1)):
            k = self.swipe(way, SCENE)
            self.assertEqual((k.focus, k.did), ('9617', ['Control.Move(5021,%d)' % step]))
            self.assertEqual(k.said.get('povil.top.used.5021'), '1', 'or the clock that shows the first film of the week brings that one back')

    def test_the_clock_of_the_first_film_asks_for_it(self):
        clocks = {t.findtext('name'): t.findtext('start') for t in ET.parse(SKIN / 'xml/Timers.xml').getroot().iter('timer')}
        for row in ('5011', '5021'):
            self.assertIn('String.IsEmpty(Window(home).Property(povil.top.used.%s))' % row, clocks['povil_rtl_' + row])

    def test_to_a_side_among_the_rows_is_the_rows_own_business(self):
        k = self.swipe('left', {'Control.IsVisible(870096)'})
        self.assertEqual((k.focus, k.did), ('5021', []))

    def test_over_a_trailer_up_and_down_only_bring_the_words_back(self):
        for way in ('up', 'down'):
            k = self.swipe(way, SCENE, alone='1')
            self.assertEqual((k.focus, k.did), ('9617', []), way)

    def test_on_the_map_of_places_nothing_moves_behind_it(self):
        for way in ('up', 'left', 'right'):
            k = self.swipe(way, SCENE, **{'inf.all': '1', 'inf.here': '5302'})
            self.assertEqual(k.focus, '5302', way)
            self.assertNotIn('Control.Move(5021,1)', k.did)
            self.assertNotIn('Control.Move(5021,-1)', k.did)


class Taps(unittest.TestCase):
    def test_the_tabs_under_a_finger_are_the_tabs(self):
        """A finger wants to see a tab before anything opens: the bar over the tabs only gives the focus."""
        bar = Phone.ids['8690']
        mine = [{p.get('name'): p.get('value') for p in i.findall('param')} for i in bar.findall('include')]
        self.assertEqual([m['id'] for m in mine], Phone.tabs)
        self.assertGreater(len(mine), 100)
        for k in ('left', 'top', 'width', 'height', 'orientation', 'align', 'itemgap'):
            self.assertEqual(bar.findtext(k), Phone.ids['9000'].findtext(k), k)
        real = {i.get('name'): i.find('definition/control') for i in Phone.include.iter('include') if i.find('definition/control') is not None}
        for m, tab in zip(mine, Phone.ids['9000'].findall('include')):
            self.assertEqual(tab.get('content'), 'POVIL_Tab_' + m['tab'])
            self.assertEqual(m['width'], real[tab.get('content')].findtext('width'), m)
        button = real['POVIL_TabTouch']
        self.assertEqual([button.findtext('visible'), button.findtext('enable')],
                         ['Control.IsVisible($PARAM[id])', '!String.IsEqual(Window(home).Property(povil.tab.open),$PARAM[tab])'])
        self.assertEqual({n.text for t in ('onfocus', 'onclick') for n in button.findall(t)}, {'SetFocus($PARAM[id])'})

    def test_the_tab_that_is_open_is_free_for_the_next_tap(self):
        k = Phone('tv')
        k.go(k.tab)
        k.look()
        self.assertEqual(k.said['povil.tab.open'], 'tv', 'its picture is on the screen: a tap opens its list')
        k.said['living.state'] = 'row'
        k.look()
        k.look()
        self.assertEqual(k.said.get('povil.tab.open', ''), '', 'among the rows a tap goes back up to the picture')

    def test_a_tap_on_the_big_picture_opens_the_page_of_its_film(self):
        area = Phone.ids[PICTURE]
        self.assertEqual(place(area), (96, 200, 1824, 846), 'the window in the wall')
        self.assertEqual(area.findtext('visible'), 'Control.IsVisible(870096) + Control.IsVisible(870093) + !Skin.TimerIsRunning(%s)' % ALONE)
        for tab, button in (('movies', '9561'), ('tv', '9563'), ('kids', '9569')):
            self.assertEqual(Phone.ids[button].findtext('label'), 'מידע נוסף')
            opened = [n.text for n in Phone.ids[button].findall('onclick')]
            here = [n for n in area.findall('onclick') if (n.get('condition') or '').startswith('String.IsEqual(Window(home).Property(povil.tab),%s)' % tab)]
            self.assertEqual([n.text for n in here], opened, tab)
        k = Phone('tv')
        k.said['povil.tab'] = 'favourites'      # no such button there: the row it stands in
        k.do(area.findall('onclick'))
        self.assertEqual((k.focus, k.did), ('5021', []))

    def test_a_tap_on_a_trailer_that_has_the_screen_only_brings_the_words_back(self):
        area = Phone.ids[SCREEN]
        self.assertEqual(place(area), (0, 0, 1920, 1080))
        self.assertEqual(area.findtext('visible'), 'Control.IsVisible(870093) + Skin.TimerIsRunning(%s)' % ALONE, 'over nothing else, or the tabs could not be touched')
        self.assertEqual([n.text for n in area.findall('onclick')], ['SetFocus($VAR[HomePlace])'])


class Areas(unittest.TestCase):
    """What can be pressed with a remote can be touched: a button nobody sees lies where the thing itself is seen."""
    def buttons(self, name):
        root = ET.parse(WINDOWS / name).getroot()
        return root, {c.get('id'): c for c in root.iter('control') if c.get('type') == 'button'}

    def window(self, holds):
        return next(f.name for f in sorted(WINDOWS.glob('*.xml')) if {c.get('id') for c in ET.parse(f).getroot().iter('control')} >= holds)

    def test_the_two_films_of_this_or_that(self):
        root, b = self.buttons(self.window({'6201', '6202', '6203'}))
        right, left = place(b['6201']), place(b['6202'])
        for x0, y0, x1, y1 in (right, left):
            self.assertGreaterEqual(min(x1 - x0, y1 - y0), 500)
            self.assertTrue(-40 <= x0 and x1 <= 1960 and 0 <= y0 and y1 <= 1080)
        self.assertTrue(left[2] <= right[0] or right[2] <= left[0], 'one of them is meant')
        dark = [c.get('condition') for c in root.iter('animation') if 'HasFocus(620' in (c.get('condition') or '')]
        self.assertTrue(dark and all('!Control.HasFocus(6201)' not in c and '!Control.HasFocus(6202)' not in c for c in dark),
                        'after a tap nothing has the focus, and neither of the two is dark')

    def test_every_piece_of_the_puzzle(self):
        root, b = self.buttons(self.window({'6455', '6461', '6470'}))
        pieces = [place(b[str(6470 + k)]) for k in range(12)]
        wide, high = pieces[1][0] - pieces[0][0], pieces[4][1] - pieces[0][1]
        for k, (x0, y0, x1, y1) in enumerate(pieces):
            self.assertEqual((round(x0 - pieces[0][0]), round(y0 - pieces[0][1])), (round(k % 4 * wide), round(k // 4 * high)))
            self.assertTrue(x1 - x0 <= wide + 1 and y1 - y0 <= high + 1 and min(x1 - x0, y1 - y0) > 150)

    def test_the_films_of_the_guess_and_the_flight(self):
        _, b = self.buttons(self.window({'6311', '6312', '6313'}))
        three = [place(b[i]) for i in ('6311', '6312', '6313')]
        self.assertTrue(all(x1 - x0 >= 400 and y1 - y0 >= 300 for x0, y0, x1, y1 in three))
        _, b = self.buttons(self.window({'6150', '6155', '6156'}))
        self.assertEqual(place(b['6156']), (0, 0, 1920, 1080), 'a tap anywhere passes over the flight')
        self.assertIn('done', b['6156'].findtext('visible'), 'and it is gone when a film was found')

    def made(self, name, **kept):
        """One of the windows of inf62.py, without the Kodi it would be drawn in."""
        window = type('WindowXMLDialog', (), {'getProperty': lambda s, k: s.said.get(k, ''), 'setProperty': lambda s, k, v: s.said.__setitem__(k, str(v)),
                                              'setFocusId': lambda s, i: None, 'close': lambda s: None, 'onAction': lambda s, a: None})
        core = types.SimpleNamespace(p=lambda k: '', store=ROOT, mon=mock.MagicMock(), allowed=lambda: True)
        m = script('inf62', xbmc=mock.MagicMock(), xbmcvfs=mock.MagicMock(), xbmcgui=types.SimpleNamespace(Window=mock.MagicMock(), WindowXMLDialog=window, WindowXML=window),
                   deep62=mock.MagicMock(), dive62=mock.MagicMock(), ask62=types.ModuleType('ask62'),
                   living60=types.SimpleNamespace(u=core, get=lambda k: '', vis=lambda c: True, Verdict=object))
        w = getattr(m, name).__new__(getattr(m, name))
        w.said = {}
        w.__dict__.update(kept)
        return w

    def test_a_tap_on_a_piece_takes_it_and_the_next_one_changes_the_two(self):
        order = [1, 0] + list(range(2, 12))
        w = self.made('Puzzle', open_=True, at=7, held=None, moves=0, order=order)
        done = []
        w.lay, w.put, w.start = lambda: None, lambda **k: done.append(k), lambda *a, **k: None
        w.onClick(6470)
        self.assertEqual((w.held, w.moves, order[0]), (0, 0, 1))
        w.onClick(6471)
        self.assertEqual((w.held, w.moves, w.order), (None, 1, list(range(12))))
        self.assertTrue(any(k.get('won') for k in done))
        w.onClick(6473)
        self.assertEqual((w.held, w.order), (None, list(range(12))), 'a finished picture stays')

    def test_a_finger_drawn_to_a_side_finds_another_film(self):
        w = self.made('Dive', said={})
        gone = []
        w.go = lambda: gone.append(1)
        swipe = lambda k: w.onAction(types.SimpleNamespace(getId=lambda: k))
        swipe(511)
        self.assertEqual(gone, [], 'while it flies nothing is found yet')
        w.said['done'] = '1'
        swipe(511)
        swipe(521)
        swipe(531)
        self.assertEqual(len(gone), 2)
        w.skip = mock.Mock()
        w.onClick(6156)
        w.skip.set.assert_called_once_with()

    def test_a_finger_drawn_upwards_uncovers_the_rest_of_the_mosaic(self):
        w = self.made('Mosaic', last=0, moving=True)
        seen = []
        w.onFocus, w.leave = seen.append, lambda *a: seen.append('left')
        for k in (531, 541):
            w.onAction(types.SimpleNamespace(getId=lambda k=k: k))
        self.assertEqual(seen, [6191, 6190])


class Wide(unittest.TestCase):
    """A phone held sideways is 20:9. Kodi keeps a film's picture in proportion there; what is drawn over it has to do the same."""
    def every(self):
        for f in sorted(list((SKIN / 'xml').glob('*.xml')) + list((SKIN / 'resources').rglob('*.xml'))):
            if f.stat().st_size:
                for c in ET.parse(f).getroot().iter('control'):
                    if c.get('type') == 'image' and c.find('texture') is not None:
                        yield f.name, c, c.find('texture'), c.find('aspectratio')

    def test_whoever_steps_out_fits_their_picture(self):
        n = 0
        for name, c, texture, aspect in self.every():
            mask = texture.get('diffuse') or ''
            if re.search(r'/deep/s\d+s?\.png$|/deep/own/o_\w+\.png$', mask):
                n += 1
                self.assertIsNotNone(aspect, (name, mask))
                self.assertEqual((aspect.text, aspect.get('scalediffuse'), aspect.get('aligny')), ('scale', 'true', 'top'), (name, mask))
                self.assertNotEqual(texture.text, 'povil/white.png', 'a square is not fitted the way a film is')
        self.assertGreater(n, 300)

    def test_what_is_fitted_with_them_has_the_shape_of_a_film(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest('Pillow (tests/requirements.txt)')
        with Image.open(SKIN / 'media/povil/deep/white.png') as im:
            self.assertEqual((im.width * 9, im.convert('RGB').getextrema()), (im.height * 16, ((255, 255),) * 3))
        for f in (SKIN / 'media/povil/deep').glob('s[0-9]*.png'):
            with Image.open(f) as im:
                self.assertLess(abs(im.width * 9 - im.height * 16), 32, f.name)

    def test_the_flight_is_drawn_for_the_screen_it_is_seen_on(self):
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            self.skipTest('Pillow (tests/requirements.txt)')
        import io
        im = Image.new('RGB', (1280, 720), (10, 20, 60))
        ImageDraw.Draw(im).rectangle((540, 100, 739, 299), fill=(255, 40, 40))         # as wide as it is high
        raw = io.BytesIO()
        im.save(raw, 'PNG')
        for width, height in ((1920, 1080), (3840, 2160), (2400, 1080), (1920, 1200)):
            gui = types.SimpleNamespace(Window=mock.MagicMock(), getScreenWidth=lambda: width, getScreenHeight=lambda: height)
            sut = script('dive62', xbmc=mock.MagicMock(), xbmcgui=gui, xbmcvfs=mock.MagicMock(), later62=mock.MagicMock(), deep62=mock.MagicMock())
            window = sut.drawn(raw.getvalue(), None, None, (1., 0, 200))[0]
            red = window.getchannel('R').point(lambda v: 255 if v > 140 else 0).getbbox()
            shape = (red[2] - red[0]) / float(red[3] - red[1]) * (width / 1920.) / (height / 1080.)       # Kodi stretches the stage to the screen
            self.assertAlmostEqual(shape, 1, delta=.05, msg=(width, height))


class Light(unittest.TestCase):
    """What is painted for nothing makes a small device slow: the middle of a frame that is empty, and drawings that are mostly air."""
    def test_a_frame_whose_middle_is_left_out_has_nothing_there(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest('Pillow (tests/requirements.txt)')
        left_out, middle = 0, {}
        for f in sorted(list((SKIN / 'xml').glob('*.xml')) + list((SKIN / 'resources').rglob('*.xml'))):
            if not f.stat().st_size:
                continue
            for t in ET.parse(f).getroot().iter():
                if t.get('infill') == 'false':
                    key = t.text, t.get('border')
                    left_out += 1
                    if key not in middle:
                        b = [int(v) for v in key[1].split(',')]
                        b = b * 4 if len(b) == 1 else b
                        with Image.open(SKIN / 'media' / key[0]) as im:
                            a = im.convert('RGBA').getchannel('A')
                            box = b[0], b[1], a.width - b[2], a.height - b[3]
                            middle[key] = a.crop(box).getextrema()[1] if box[2] > box[0] and box[3] > box[1] else 0
        self.assertGreater(left_out, 150)
        self.assertEqual({k: v for k, v in middle.items() if v}, {})
        self.assertIn('povil/deep/rim.png', {k[0] for k in middle})

    def test_the_light_on_the_wall_and_the_floating_ones_are_where_something_is(self):
        home = (SKIN / 'xml/Home.xml').read_text(encoding='utf-8')
        self.assertNotRegex(home, r'povil/deep/(?:glow|bokeh)\.png')
        parts = {}
        for g in ET.fromstring(home).iter('control'):
            names = [c.findtext('texture') or '' for c in g.findall('control')]
            m = re.match(r'povil/deep/(glow|bokeh)_0\.png', names[0] if names else '')
            if m:
                w, h = float(g.findtext('width')), float(g.findtext('height'))
                boxes = [place(c) for c in g.findall('control')]
                parts[m[1]] = sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in boxes) / (w * h)
                for i, a in enumerate(boxes):
                    for b in boxes[:i]:
                        self.assertFalse(min(a[2], b[2]) - max(a[0], b[0]) > .01 and min(a[3], b[3]) - max(a[1], b[1]) > .01, 'nothing is lit twice')
        self.assertEqual(sorted(parts), ['bokeh', 'glow'])
        self.assertLess(parts['bokeh'], .4)
        self.assertLess(parts['glow'], .6)


of_the_look_before(globals(),
                   'Areas.test_the_two_films_of_this_or_that',
                   'Light.test_a_frame_whose_middle_is_left_out_has_nothing_there',
                   'Light.test_the_light_on_the_wall_and_the_floating_ones_are_where_something_is',
                   'Wide.test_whoever_steps_out_fits_their_picture')


if __name__ == '__main__':
    unittest.main()
