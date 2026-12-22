"""Onyx 3.0: the living look. The home is one hall: the row on stage stands in the middle of the screen, drawn as slabs
around its chosen title, and the real lists behind it are invisible engines (keys, content, clicks). The look before it
ships beside it (looks/classic), one press away. What each test keeps was found on a real Kodi 21 screen.
"""
import ast
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import time
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from onyx_windows import window

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / 'skin.povil.onyx'
XML = SKIN / 'xml'
CLASSIC = SKIN / 'looks/classic'
NOTHING = 'אין כרגע מה להציג כאן'
# rows of the hall, by tab
ROWS = {'movies': range(5011, 5018), 'tv': range(5021, 5028), 'israeli': range(5031, 5034), 'live': range(5041, 5044),
        'kids': range(5051, 5057), 'favourites': range(5061, 5069), 'hub': range(5091, 5100),
        'continue': range(5101, 5104)}


# The tests run the skin's own scripts: no compiled copy may stay in the package.
bytecode = mock.patch.object(sys, 'dont_write_bytecode', True)


def setUpModule():
    bytecode.start()


def tearDownModule():
    bytecode.stop()


def text(path):
    return path.read_text(encoding='utf-8')


def number(control, tag):
    value = control.findtext(tag) or '0'
    return int(value) if re.match(r'-?\d+$', value) else 0


class Hall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = ET.parse(XML / 'Home.xml').getroot()
        cls.old = ET.parse(CLASSIC / 'xml/Home.xml').getroot()
        cls.includes = ET.parse(XML / 'Includes_POVIL_Home.xml').getroot()
        cls.parent = {c: p for p in cls.home.iter() for c in p}
        cls.ids = {c.get('id'): c for c in cls.home.iter('control') if c.get('id')}
        cls.variables = {v.get('name'): v for v in cls.includes.findall('variable')}
        # the hall's own questions, each answered once by an invisible picture: 870000 and on
        cls.holders = {c.get('description'): c for c in cls.home.iter('control') if re.match(r'87\d{4}$', c.get('id') or '')}

    def place(self, control):
        x = y = 0
        while control is not None:
            if control.tag == 'control':
                x, y = x + number(control, 'left'), y + number(control, 'top')
            control = self.parent.get(control)
        return x, y

    def asks(self, name):
        return self.holders[name].findtext('visible')

    def test_every_question_of_the_hall_has_its_answer(self):
        home, includes = text(XML / 'Home.xml'), text(XML / 'Includes_POVIL_Home.xml')
        self.assertNotIn('$EXP[Lv', home + includes, 'a name left unanswered is always false')
        asked = set(re.findall(r'Control\.IsVisible\((87\d{4})\)', home + includes))
        there = {c.get('id') for c in self.holders.values()}
        self.assertGreater(len(asked), 200)
        self.assertEqual(asked - there, set())
        for name in set(re.findall(r'\$VAR\[(Lv\w+)\]', home + includes)):
            self.assertIn(name, self.variables)

    def test_each_row_stands_behind_the_middle_slab_only_while_it_is_on_stage(self):
        for tab, rows in ROWS.items():
            for rid in rows:
                with self.subTest(rid):
                    row = self.ids[str(rid)]
                    # one title wide, off the screen: the slabs draw it
                    self.assertEqual((row.findtext('width'), row.findtext('height')), ('300', '420'))
                    self.assertEqual(row.find('itemlayout').get('width'), '300')
                    self.assertEqual(self.place(row), (-4000, 380))
                    # a touch is asked in the parent's own measure
                    x, y = self.place(self.parent[row])
                    hit = {k: int(v) for k, v in row.find('hitrect').attrib.items()}
                    self.assertEqual((x + hit['x'], y + hit['y'], hit['w'], hit['h']), (-4810, 380, 1920, 420))
                    slides = [a for a in row.findall('animation') if a.get('end') == '4810,0']
                    self.assertEqual(len(slides), 1)
                    on = self.holders['LvOn_%d' % rid].get('id')
                    self.assertIn('Control.IsVisible(%s)' % on, slides[0].get('condition'))
                    focus = [n.text for n in row.findall('onfocus')]
                    for word in ('living.par,%s' % ('A' if rid % 2 else 'B'), 'living.state,row', 'living.%s,%d' % ('A' if rid % 2 else 'B', rid)):
                        self.assertIn('SetProperty(%s,home)' % word, focus)

    def test_a_touch_that_focuses_nothing_leaves_the_row_on_stage(self):
        # Kodi drops the focus after a finger's tap; the hall asks what was last chosen, never what has the focus
        for name, holder in self.holders.items():
            if re.match(r'Lv(On|Show|Row|Top|Full|Tab|First)', name):
                self.assertNotIn('HasFocus', holder.findtext('visible') if 'povil_rtl' not in holder.findtext('visible') else '', name)

    def test_a_finger_reaches_every_slab_and_the_rows_above_and_below(self):
        touch = next(c for c in self.home.iter('control') if c.get('description') == 'living touch')
        over = next(c for c in self.home.iter('control') if c.get('description') == 'over the picture')
        self.assertIs([c for c in over if c.tag == 'control'][-1], touch, 'over everything, so each takes its own taps')
        buttons = {int(c.get('id')): c for c in touch.iter('control') if c.get('type') == 'button'}
        moves = {}
        for i, button in buttons.items():
            self.assertFalse(button.findtext('texturefocus') or button.findtext('texturenofocus'))
            clicks = [n.text for n in button.findall('onclick')]
            if i in (8596, 8597):
                self.assertEqual(clicks, ['SetFocus($VAR[%s])' % ('LvNextId' if i == 8596 else 'LvPrevId')])
                continue
            self.assertEqual([n.text for n in button.findall('onfocus')], ['SetFocus($VAR[LvCur])'])
            self.assertEqual(clicks[0], 'SetFocus($VAR[LvCur])')
            step = int(re.match(r'Control\.Move\(\$VAR\[LvCur\],(-?\d+)\)$', clicks[1]).group(1))
            moves.setdefault(i // 20, set()).add(step)
            # none of them covers the middle: there lies the list itself (open, long press, drag, wheel)
            left, right = number(button, 'left'), number(button, 'left') + number(button, 'width')
            self.assertTrue(right <= 960 - 131 or left >= 960 + 131, i)
        self.assertEqual(sorted(map(sorted, moves.values()), key=len),
                         [[-2, -1, 1, 2], [-4, -3, -2, -1, 1, 2, 3, 4], [-4, -3, -2, -1, 1, 2, 3, 4]])
        rows = {str(r) for tab in ROWS.values() for r in tab}
        self.assertEqual({v.text for v in self.variables['LvCur']}, rows)
        self.assertLessEqual({v.text for v in self.variables['LvNextId']}, rows)

    def test_keys_still_go_from_row_to_row_as_before(self):
        def ways(root, rid):
            row = root.find(".//control[@id='%d']" % rid)
            return {t: [(re.sub(r'Control\.IsVisible\(87\d+\)|\s', '', n.get('condition') or ''), n.text) for n in row.findall(t)]
                    for t in ('onup', 'ondown', 'onclick', 'onback')}
        for rows in ROWS.values():
            for rid in rows:
                self.assertEqual(ways(self.home, rid), ways(self.old, rid), rid)
                a, b = (r.find(".//control[@id='%d']/content" % rid) for r in (self.home, self.old))
                self.assertEqual((a.text, a.attrib), (b.text, b.attrib), rid)

    def test_a_tab_with_nothing_in_it_says_so_and_a_row_that_asks_again_waits(self):
        says = [c for c in self.home.iter('control') if c.findtext('label') == NOTHING]
        self.assertEqual(len(says), 1, 'one place, in the middle of the hall')
        when = self.asks('LvNothing')
        self.assertIn('!Control.IsVisible(%s)' % self.holders['LvFull'].get('id'), when)
        full = self.asks('LvFull')
        for tab in ('movies', 'tv', 'israeli', 'live', 'kids', 'hub'):
            first = ROWS[tab][0]
            self.assertIn('String.IsEqual(Window(home).Property(povil.tab),%s)' % tab, when)
            self.assertIn('String.IsEqual(Window(home).Property(povil.retry.%d),2)' % first, when, 'only once the retries are spent')
            self.assertIn('!Integer.IsGreater(Container(%d).NumItems,0) + !String.IsEqual(Window(home).Property(povil.retry.%d),2)'
                          % (first, first), full, 'its dark slabs stay up while it retries')

    def test_what_the_last_visit_kept_stands_in_the_hall(self):
        group = next(c for c in self.home.iter('control') if c.get('description') == 'from the last visit')
        shown = [t.text for t in group.iter('texture') if 'studio.last' in (t.text or '')]
        self.assertEqual(shown, ['$INFO[Window(home).Property(studio.last%d)]' % n for n in (4, 3, 2, 1, 0)], 'the nearest is drawn last')
        self.assertEqual(text(XML / 'Home.xml').count('studio.last0)]'), 1, 'and nowhere else')
        first = self.variables['LvTitle'].find('value')
        self.assertEqual((first.get('condition'), first.text), (group.findtext('visible'), '$VAR[StudioSavedWeek]'))

    def test_the_build_s_ranking_keeps_its_places_its_arrows_and_its_gold(self):
        for rid, side in ((5011, 'A'), (5021, 'A')):
            for n in range(-4, 5):
                at = 'Container(%d).ListItem%s.' % (rid, '(%d)' % n if n else '')
                places = ' '.join(v.text or '' for v in self.variables['LvNo_%s_p_%d' % (side, n)])
                self.assertIn('$INFO[%sProperty(povil_rank)].png' % at, places)
                for name, prop in (('LvChg', 'povil_change'), ('LvArr', 'povil_arrow')):
                    self.assertIn('$INFO[%sProperty(%s)]' % (at, prop), ' '.join(v.text or '' for v in self.variables['%s_%s_p_%d' % (name, side, n)]))
        self.assertTrue([c for c in self.home.iter('control') if (c.findtext('texture') or '').endswith('lau0.png')], 'the laurel')
        for n in range(1, 31):
            for kind in 'go':
                self.assertTrue((SKIN / ('media/povil/living/%s%d.png' % (kind, n))).is_file(), (kind, n))

    def test_a_service_s_page_marks_what_it_shows(self):
        for i in range(9208, 9216):
            chip = self.ids[str(i)]
            self.assertEqual(chip.find('texturenofocus').get('colordiffuse'), '$VAR[POVIL_ChipFill_%d]' % i)
            self.assertEqual(chip.findtext('textcolor'), '$VAR[POVIL_ChipText_%d]' % i)
            chosen, rest = self.variables['POVIL_ChipFill_%d' % i]
            self.assertIn('povil.hub.', chosen.get('condition'))
            self.assertNotEqual(chosen.text, rest.text)

    def test_nothing_a_viewer_could_press_is_gone(self):
        def actions(root):
            return {re.sub(r'\s+', ' ', n.text or '') for t in ('onclick', 'onload', 'onunload', 'onback') for n in root.iter(t)}
        self.assertEqual(actions(self.old) - actions(self.home) - {'RunScript(special://skin/scripts/look60.py,living)'}, set())
        buttons = {c.get('id') for c in self.old.iter('control') if c.get('type') in ('button', 'togglebutton') and c.get('id')}
        self.assertEqual(buttons - set(self.ids), set())

    def test_the_ratings_stand_between_the_details_and_the_plot(self):
        row = next(c for c in self.home.iter('control') if c.get('type') == 'grouplist' and c.get('description') == 'ratings')
        plot = next(c for c in self.home.iter('control') if c.get('description') == 'plot' and c.get('type') == 'textbox')
        self.assertGreaterEqual(self.place(plot)[1], self.place(row)[1] + number(row, 'height'))


class BothLooks(unittest.TestCase):
    def test_the_look_before_ships_whole_and_goes_back_file_for_file(self):
        kept = [f.relative_to(CLASSIC) for f in CLASSIC.rglob('*') if f.is_file()]
        self.assertGreater(len(kept), 80)
        for rel in kept:
            self.assertNotIn(rel.parts[0], ('addon.xml', 'fonts', 'changelog.txt'), rel)
            now = SKIN / rel
            self.assertTrue(now.is_file(), '%s: the new look has it too' % rel)
            self.assertNotEqual(now.read_bytes(), (CLASSIC / rel).read_bytes(), '%s is kept twice for nothing' % rel)
        for look, other in ((XML / 'Home.xml', 'classic'), (CLASSIC / 'xml/Home.xml', 'living')):
            self.assertIn('look60.py,%s' % other, text(look), 'the way to the other look')

    def test_every_picture_of_the_new_look_is_there_and_used(self):
        folder = SKIN / 'media/povil/living'
        source = ''.join(text(f) for f in SKIN.rglob('*') if f.suffix in ('.xml', '.py') and 'looks' not in f.relative_to(SKIN).parts)
        named = set(re.findall(r'living/([\w.-]+\.(?:png|jpg))', source))
        self.assertEqual({n for n in named if not (folder / n).is_file()} - {'dark%d.png' % n for n in range(4)} - {'lit%d.png' % n for n in range(4)}, set())
        series = set(re.findall(r'living/([a-z]+)\$INFO', source))
        spare = [f.name for f in folder.iterdir() if f.name not in named and re.sub(r'\d+$', '', f.stem) not in series
                 and f.name not in source]
        self.assertEqual(spare, [])

    def test_no_condition_asks_kodi_for_a_name_it_does_not_have(self):
        # Kodi takes an unknown name for "false" and only says so in its log. System.HasTouch hid the taps of this
        # home; Skin.TimerElapsed kept a row that came back empty from ever asking again (Onyx 1.0.3 to 2.4.2)
        for folder in (XML, CLASSIC / 'xml', SKIN / 'resources'):
            for f in folder.rglob('*.xml'):
                body = text(f)
                self.assertNotIn('System.HasTouch', body, f)
                self.assertIsNone(re.search(r'Skin\.TimerElapsed\(', body), f)
                if f.name not in ('MyFavourites.xml', 'MyGames.xml', 'MyMusicNav.xml', 'MyVideoNav.xml'):
                    # (there it has always been "true"; changing it would hide a panel under every dialog)
                    self.assertNotIn('System.HasModalDialog', body, f)

    def test_an_empty_row_asks_twice_more_in_both_looks(self):
        for path in (XML / 'Timers.xml', CLASSIC / 'xml/Timers.xml'):
            retries = [t for t in ET.parse(path).getroot().iter('timer') if (t.findtext('name') or '').startswith('povil_retry_')]
            self.assertEqual(len(retries), 34)
            for timer in retries:
                self.assertTrue(timer.findtext('stop').startswith('Integer.IsGreaterOrEqual(Skin.TimerElapsedSecs(%s),3) | ' % timer.findtext('name')))


class Scripts(unittest.TestCase):
    def test_every_script_reads_as_python_3_8(self):
        for f in (SKIN / 'scripts').glob('*60.py'):
            ast.parse(text(f), str(f), feature_version=(3, 8))

    def test_the_recap_uses_a_model_nothing_else_does_and_the_viewer_s_own_key(self):
        source = text(SKIN / 'scripts/living60.py')
        self.assertEqual(set(re.findall(r'gemini-[a-z0-9.-]+', source)), {'gemini-3-flash-preview'}, 'one model, no second one')
        self.assertNotRegex(source, r'AIza[0-9A-Za-z_-]{10}', 'no key of ours')
        for folder in ('service.subtitles.kodipovilai', 'plugin.program.kodipovilwizard'):
            for f in (ROOT / folder).rglob('*.py'):
                self.assertNotIn('gemini-3-flash-preview', text(f), f)

    def test_what_a_window_asks_not_to_show_can_be_asked_for_again(self):
        """Every "do not ask me" of the new look has its switch in the settings."""
        offered = text(XML / 'SkinSettings.xml')
        for name in set(re.findall(r'Skin\.HasSetting\((LivingNo\w+)\)', text(SKIN / 'scripts/living60.py') + text(XML / 'Timers.xml'))):
            self.assertIn('Skin.ToggleSetting(%s)' % name, offered)

    def test_the_recap_says_where_the_lines_go(self):
        self.assertIn('Gemini של Google', text(SKIN / 'resources/skins/Default/1080i/LivingRecap60.xml'))


class Cut(BaseException):
    """The power went."""


class Switch(unittest.TestCase):
    """The look switch replaces files of the running skin. Whatever stops it, the viewer ends with one whole look."""
    COUNT = 10   # the fewest a look may have; every step of the switch is stopped once

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / 'skin'
        self.names = ['xml/Home.xml', 'xml/Font.xml', 'scripts/a.py'] + ['xml/w%d.xml' % n for n in range(self.COUNT - 3)]
        self.look = {look: {n: ('%s of %s ' % (n, look) + ('<window povil_child="x">' if (look, n) == ('living', 'xml/Home.xml') else '') + 'x' * 90).encode()
                            for n in self.names} for look in ('living', 'classic')}
        self.fresh()
        self.props, self.classic, self.notes = {}, False, []
        self.at, self.fault = 0, None
        home = types.SimpleNamespace(getProperty=lambda k: self.props.get(k, ''), setProperty=self.props.__setitem__,
                                     clearProperty=lambda k: self.props.pop(k, None))
        fake = dict(
            xbmc=types.SimpleNamespace(LOGWARNING=2, log=lambda *a: None, sleep=lambda n: None, getSkinDir=lambda: 'skin.povil.onyx',
                                       getInfoLabel=lambda n: '1', getCondVisibility=lambda c: c == 'Skin.HasSetting(LivingClassic)' and self.classic,
                                       executebuiltin=self.builtin, Monitor=lambda: types.SimpleNamespace(waitForAbort=lambda n: False)),
            xbmcgui=types.SimpleNamespace(Window=lambda n: home, Dialog=lambda: types.SimpleNamespace(notification=lambda *a, **k: self.notes.append(a[1]))),
            xbmcvfs=types.SimpleNamespace(translatePath=lambda n: str(self.root if n == 'special://skin/' else self.root.parent / 'addons')))
        spec = importlib.util.spec_from_file_location('look60_under_test', SKIN / 'scripts/look60.py')
        self.sut = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, fake):
            spec.loader.exec_module(self.sut)
        real = types.SimpleNamespace(replace=os.replace, fsync=lambda fd: None, remove=os.remove)   # (waiting for a real disk thousands of times proves nothing)

        def step(kind, act, *args):
            self.at += 1
            if self.fault:
                self.fault(kind, self.at, args)
            return act(*args)
        patches = [mock.patch.object(self.sut.os, kind, lambda *a, kind=kind: step(kind, getattr(real, kind), *a)) for kind in ('replace', 'fsync', 'remove')]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def fresh(self, version='3.0.0'):
        shutil.rmtree(self.root, ignore_errors=True)
        for name, data in list(self.look['living'].items()) + [('looks/classic/' + n, d) for n, d in self.look['classic'].items()]:
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_bytes(data)
        (self.root / 'addon.xml').write_text('<?xml version="1.0"?>\n<addon id="skin.povil.onyx" version="%s"/>' % version)

    def builtin(self, name, wait=False):
        if 'LivingClassic' in name:
            self.classic = name.startswith('Skin.SetBool')

    def start(self):
        """Kodi starts again and Home opens: what its onload lines ask for."""
        self.props.clear()
        living = b'povil_child=' in (self.root / 'xml/Home.xml').read_bytes()
        if living == self.classic:
            self.sut.change('classic' if self.classic else 'living', True)
        if not self.props.get('living.whole'):
            self.sut.resume()

    def assertLook(self, look, why=''):
        wrong = [n for n in self.names if (self.root / n).read_bytes() != self.look[look][n]]
        self.assertEqual(wrong, [], why)

    def assertClean(self, why=''):
        self.assertEqual([str(f) for f in self.root.rglob('*') if f.name.endswith('.new') or f.name == '.swap'], [], why)

    def round_trip(self, why):
        for look in ('classic', 'living') if not self.classic else ('living', 'classic', 'living'):
            self.sut.change(look, False)
            self.assertLook(look, why)
        self.assertClean(why)

    def steps(self, look):
        self.at, self.fault = 0, None
        self.sut.change(look, False)
        self.assertLook(look)
        return self.at

    def test_there_and_back(self):
        self.round_trip('nothing stopped it')
        self.assertEqual(self.notes, [])

    def test_a_trailer_is_told_to_stop_before_the_wait_for_its_end(self):
        said = []

        def video(c):
            if c == 'Player.HasVideo':
                said.append(bool(self.props.get('living.look')))
                return self.playing > len(said)
            return c == 'Skin.HasSetting(LivingClassic)' and self.classic
        with mock.patch.object(self.sut.xbmc, 'getCondVisibility', video):
            self.playing = 3
            self.sut.change('classic', False)
            self.assertLook('classic', 'after the trailer ended')
            said.clear()
            self.playing = 999
            self.sut.change('living', False)
        self.assertLook('classic', 'a film that goes on')
        self.assertTrue(all(said))
        self.assertEqual(self.notes, ['אפשר להחליף מראה כשלא מתנגן סרטון'])
        self.assertNotIn('living.look', self.props)

    def test_a_cut_at_any_moment_is_put_right_by_the_next_home(self):
        there, back = self.steps('classic'), self.steps('living')
        self.assertGreater(min(there, back), 2 * self.COUNT)
        for look, count in (('classic', there), ('living', back)):
            for stop in range(1, count + 1):
                with self.subTest(to=look, stop=stop):
                    self.fresh()
                    self.fault, self.classic = None, False
                    self.props.clear()
                    if look == 'living':
                        self.sut.change('classic', True)
                    was, self.at = self.classic, 0

                    def cut(kind, at, args):
                        if at == stop:
                            if kind == 'fsync':
                                os.ftruncate(args[0], 20)   # and half of what was written is lost
                            raise Cut
                    self.fault = cut
                    with self.assertRaises(Cut):
                        self.sut.change(look, False)
                    self.fault = None
                    self.start()
                    self.assertEqual(self.classic, was, 'the choice itself was not made yet')
                    self.assertLook('classic' if was else 'living', 'the look the viewer still has')
                    self.assertClean()
                    self.round_trip('after a cut')

    def test_a_cut_is_put_right_for_a_profile_that_chose_the_other_look(self):
        back = [self.steps('classic'), self.steps('living')][1]
        for stop in range(1, back + 1):
            self.fresh()
            self.fault, self.classic = None, False
            self.sut.change('classic', True)
            self.at = 0

            def cut(kind, at, args):
                if at == stop:
                    raise Cut
            self.fault = cut
            with self.assertRaises(Cut):
                self.sut.change('living', False)
            self.fault, self.classic = None, False   # the profile that opens next has the new look
            self.start()
            self.assertLook('living', stop)
            self.assertClean(stop)

    def test_a_full_disk_never_leaves_an_empty_file(self):
        for look in ('classic', 'living'):
            count = [self.steps('classic'), self.steps('living')][look == 'living']
            for stop in range(1, count + 1):
                with self.subTest(to=look, stop=stop):
                    self.fresh()
                    self.fault, self.classic, self.notes = None, False, []
                    if look == 'living':
                        self.sut.change('classic', True)
                    was, self.at = self.classic, 0

                    def full(kind, at, args):
                        if at >= stop and kind == 'fsync':
                            os.ftruncate(args[0], 0)
                            raise OSError(28, 'No space left on device')
                    self.fault = full
                    self.sut.change(look, False)
                    self.assertEqual([n for n in self.names if not (self.root / n).stat().st_size], [])
                    if self.classic == was:
                        self.assertEqual(len(self.notes), 1)
                        self.assertLook('classic' if was else 'living')
                    else:
                        self.assertLook(look)
                    self.assertClean()
                    self.fault = None
                    self.round_trip('there is room again')

    def test_a_file_somebody_holds_puts_the_look_back(self):
        def held(kind, at, args):
            if kind == 'replace' and str(args[1]).endswith('w5.xml') and 'looks' not in str(args[1]):
                raise PermissionError(13, 'in use')
        self.fault = held
        self.sut.change('classic', False)
        self.assertFalse(self.classic)
        self.assertLook('living')
        self.assertClean()
        self.assertEqual(self.notes, ['לא הצלחנו להחליף מראה. לא השתנה כלום'])

    def test_when_even_the_way_back_fails_it_is_finished_later(self):
        def held(kind, at, args):
            if kind == 'replace' and re.search(r'xml.w[25]\.xml$', str(args[1])) and 'looks' not in str(args[1]) and (
                    str(args[1]).endswith('w5.xml') or self.at > 60):
                raise PermissionError(13, 'in use')
        self.fault = held
        self.sut.change('classic', False)
        self.assertFalse(self.classic)
        self.assertEqual(len(self.notes), 1)
        self.assertNotIn('לא השתנה כלום', self.notes[0])
        self.assertTrue((self.root / 'looks/.swap').is_file())
        self.assertNotIn('living.whole', self.props, 'the next Home asks')
        self.fault = None
        self.sut.resume()
        self.assertLook('living')
        self.assertClean()
        self.round_trip('finished')

    def test_an_update_of_the_skin_makes_the_kept_look_and_the_note_old(self):
        self.sut.change('classic', True)
        kept = {n: (self.root / 'looks/living' / n).read_bytes() for n in self.names}
        self.look['living'] = {n: d + b' newer' for n, d in self.look['living'].items()}
        self.fresh('3.0.1')
        for n, data in kept.items():   # an update that lays the files over the folder
            (self.root / 'looks/living' / n).parent.mkdir(parents=True, exist_ok=True)
            (self.root / 'looks/living' / n).write_bytes(data)
        (self.root / 'looks/living/.whole').write_text('living 3.0.0')
        (self.root / 'looks/.swap').write_text('classic 3.0.0')
        self.start()
        self.assertLook('classic')
        self.sut.change('living', False)
        self.assertLook('living', 'the files of the update, not the ones kept before it')


    def test_an_update_that_lands_in_the_middle_leaves_the_updated_skin_whole(self):
        for look in ('classic', 'living'):
            count = [self.steps('classic'), self.steps('living')][look == 'living']
            for chosen in (False, True):   # what the profile that opens next has chosen
                for stop in range(1, count + 1):
                    with self.subTest(to=look, stop=stop, chosen=chosen):
                        self.fresh()
                        self.fault, self.classic = None, False
                        if look == 'living':
                            self.sut.change('classic', True)
                        self.at = 0

                        def update(kind, at, args):
                            if at == stop:
                                self.fresh('3.0.1')
                        self.fault = update
                        try:
                            self.sut.change(look, True)
                        except OSError:   # the script itself may fall; the files are what matters
                            pass
                        self.fault, self.classic = None, chosen
                        for _ in range(2):
                            self.start()
                        self.assertLook('classic' if chosen else 'living')
                        self.assertClean()


LABELS = (('And.Then.There.Were.None.2015.WEB', 'And Then There Were 2015 WEB'), ('[Grp] Some Anime - 05 [1080p]', 'Grp] Some Anime 05 [1080p]'),
          ('(Grp) Other Anime (2019) - 07', 'Grp) Other Anime (2019) 07'),
          ('La.La.Land.2016.ITA.ENG.1080p', 'La La Land 2016 ITA ENG 1080p'), ('Dan.in.Real.Life.2007.1080p', 'Dan in Real Life 2007 1080p'))


class SubtitleFile(unittest.TestCase):
    def finder(self, folder, shown, playing='D:/films/Some.Film.mkv'):
        """subs60 over one folder. `shown` is what Kodi says about the subtitle on the screen: [name, language]."""
        reply = lambda q: json.dumps({'result': {'subtitleenabled': True, 'currentsubtitle': {'name': shown[0], 'language': shown[1]}}})
        fake = dict(xbmc=types.SimpleNamespace(executeJSONRPC=reply, getLocalizedString=lambda n: '(\u05d7\u05d9\u05e6\u05d5\u05e0\u05d9)',
                                               Player=lambda: types.SimpleNamespace(getPlayingFile=lambda: playing)),
                    xbmcvfs=types.SimpleNamespace(translatePath=lambda n: folder))
        spec = importlib.util.spec_from_file_location('subs60_under_test', SKIN / 'scripts/subs60.py')
        sut = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, fake):
            spec.loader.exec_module(sut)
        return sut

    def test_a_name_without_a_file_does_not_read_six_folders_every_few_seconds(self):
        with tempfile.TemporaryDirectory() as folder:
            shown = ['A Film 2024 1080p WEB (חיצוני)', 'heb']
            sut = self.finder(folder, shown)
            reads, now = [], [1000.0]
            real = os.scandir
            with mock.patch.object(sut.os, 'scandir', lambda f: reads.append(f) or real(f)), mock.patch.object(sut.time, 'monotonic', lambda: now[0]):
                for _ in range(10):
                    self.assertIsNone(sut.loaded(Path(folder)))
                    now[0] += 4
                self.assertEqual(len(reads), 6)
                (Path(folder) / 'A.Film.2024.1080p.WEB.he.srt').write_text('x')
                now[0] += 30
                self.assertEqual(sut.loaded(Path(folder)).name, 'A.Film.2024.1080p.WEB.he.srt', 'it is looked for again after a minute')
                shown[0] = 'Another Film 2023 720p (חיצוני)'
                (Path(folder) / 'Another.Film.2023.720p.srt').write_text('x')
                self.assertEqual(sut.loaded(Path(folder)).name, 'Another.Film.2023.720p.srt', 'another subtitle is looked for at once')

    def test_a_subtitle_named_like_its_film_is_found_though_kodi_shows_no_name(self):
        """Kodi leaves the part a subtitle shares with the film's name out of what it shows, also over an encoded address."""
        release = 'Some.Film.2024.1080p.WEB-DL-GRP'
        for playing in ('D:/films/%s.mkv' % release, 'http://127.0.0.1/dl/x/%s.mkv?token=1|User-Agent=x' % release):
            with tempfile.TemporaryDirectory() as folder:
                shown = ['a (חיצוני)', 'heb']
                sut = self.finder(folder, shown, playing)
                for name in ('.a.he.srt', '.he.srt'):
                    (Path(folder) / (release + name)).write_text('שלום', encoding='utf-8')
                self.assertEqual(sut.loaded(Path(folder)).name, release + '.a.he.srt')
                shown[0] = '(חיצוני)'
                self.assertEqual(sut.loaded(Path(folder)).name, release + '.he.srt')
                shown[0] = 'English'
                self.assertIsNone(sut.loaded(Path(folder)), 'a track inside the film is no file')

    def test_the_translation_is_read_and_not_the_file_it_was_made_from(self):
        with tempfile.TemporaryDirectory() as folder:
            shown = ['Some Film 2024 1080p WEB GRP (חיצוני)', 'heb']
            sut = self.finder(folder, shown)
            hebrew, english = Path(folder) / 'Some.Film.2024.1080p.WEB.GRP.he.srt', Path(folder) / 'Some.Film.2024.1080p.WEB.GRP.srt'
            hebrew.write_text('1\n00:00:01,000 --> 00:00:02,000\nשלום לך\n', encoding='utf-8')
            english.write_text('1\n00:00:01,000 --> 00:00:02,000\nHello there\n', encoding='utf-8')
            os.utime(hebrew, (1, 1))
            self.assertEqual(sut.loaded(Path(folder)), hebrew)
            shown[1] = ''
            self.assertEqual(sut.loaded(Path(folder)), english, 'and the other way round')


    def test_a_film_with_a_longer_name_keeps_its_subtitle_to_itself(self):
        """Kodi shows no name at all for Rocky.he.srt over Rocky.mkv: what is left of the other names has to be a language."""
        for film, other in (('Rocky', 'Rocky.II.he.srt'), ('Rocky', 'Rocky.II.srt'), ('Some.Film.2024', 'Some.Film.2024.WEB.GRP.he.srt')):
            with tempfile.TemporaryDirectory() as folder:
                shown = ['(\u05d7\u05d9\u05e6\u05d5\u05e0\u05d9)', 'heb']
                sut = self.finder(folder, shown, 'D:/films/%s.mkv' % film)
                (Path(folder) / other).write_text('x')
                self.assertIsNone(sut.loaded(Path(folder)), other)
                (Path(folder) / (film + '.he.srt')).write_text('x')
                sut.memo[:] = [None, None]
                self.assertEqual(sut.loaded(Path(folder)).name, film + '.he.srt')

    def test_names_kodi_shows_without_a_word_or_a_sign(self):
        """The labels are Kodi 21's own, copied from its screen."""
        for stem, label in LABELS:
            with tempfile.TemporaryDirectory() as folder:
                sut = self.finder(folder, [label + ' (\u05d7\u05d9\u05e6\u05d5\u05e0\u05d9)', 'heb'], 'http://127.0.0.1/dl/12')
                (Path(folder) / (stem + '.he.srt')).write_text('x')
                self.assertEqual(sut.loaded(Path(folder)).name, stem + '.he.srt')

    def test_a_newer_file_of_another_film_is_never_taken_for_the_one_on_the_screen(self):
        """Kodi also drops Hebrew letters a name starts with. What is left may be "2" or "1080p WEB DL": no way to tell a film by."""
        stream = 'http://127.0.0.1/dl/12'
        for playing, label, language, right, other in (
                ('D:/films/Rocky.mkv', '1080p WEB DL', 'heb', 'Rocky.1080p.WEB-DL.he.srt', 'הסרט.1080p.WEB-DL.he.srt'),
                ('D:/films/Rocky.mkv', 'a', 'heb', 'Rocky.a.he.srt', 'הסרט.a.he.srt'),
                ('D:/films/Rocky.mkv', '2', 'heb', None, 'מלחמה 2.he.srt'),
                (stream, '2', 'heb', None, 'רמבו 2.he.srt'),
                (stream, '1080p WEB DL', 'heb', None, 'אחר.1080p.WEB-DL.he.srt'),
                (stream, 'Some Anime 05', 'eng', 'Some Anime - 05.en.srt', '[Grp] Some Anime - 05.srt'),
                (stream, 'Film Name 2024', 'heb', 'Film.Name.2024.he.srt', 'Film Name (2024).he.srt')):
            with tempfile.TemporaryDirectory() as folder:
                sut = self.finder(folder, [label + ' (\u05d7\u05d9\u05e6\u05d5\u05e0\u05d9)', language], playing)
                for name, when in ((right, 1000), (other, 2000)):
                    if name:
                        (Path(folder) / name).write_text('x')
                        os.utime(Path(folder) / name, (when, when))
                found = sut.loaded(Path(folder))
                self.assertEqual(found and found.name, right, (playing, other))

    def test_short_hebrew_lines_stay(self):
        with tempfile.TemporaryDirectory() as folder:
            spec = importlib.util.spec_from_file_location('story60_under_test', SKIN / 'scripts/story60.py')
            story = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(story)
            f = Path(folder) / 'x.srt'
            f.write_text('\n\n'.join('%d\n00:00:%02d,000 --> 00:00:%02d,500\n%s' % (n, n, n, t) for n, t in enumerate(('ה-5?', 'א, 7', 'Hello', '...', '- - 12'), 1)), encoding='utf-8')
            self.assertEqual(len(story.lines(f)), 3)
            self.assertEqual(len(story.hebrew(story.lines(f))), 2)


class Translation(unittest.TestCase):
    """MoranSubs hands an AI translation over in parts: Hebrew as far as it got, the source's own lines after it."""
    TOTAL, LAST = 6000, 5700

    def player(self, folder):
        props = {}
        home = types.SimpleNamespace(clearProperty=lambda k: props.pop(k, None))
        self.now, self.notes = [2400.0], []
        kodi = types.SimpleNamespace(getTotalTime=lambda: float(self.TOTAL), getPlayingFile=lambda: 'film.mkv', getTime=lambda: self.now[0], isPlayingVideo=lambda: True)
        self.path = Path(folder) / 'Some.Film.a.he.srt'
        u = types.SimpleNamespace(p=lambda k: props.get(k, ''), setp=props.__setitem__, get=lambda n: '', vis=lambda c: False, call=lambda c: None, home=home,
                                  store=Path(folder), subtitle=lambda player: self.path, cue_shift=lambda n: 0.0, note=self.notes.append, digest=lambda n: n, allowed=lambda: True)
        fake = dict(xbmc=types.SimpleNamespace(log=lambda *a: None, LOGWARNING=2, sleep=lambda n: None, Player=lambda: kodi),
                    xbmcgui=types.SimpleNamespace(WindowXMLDialog=object, WindowDialog=object, Dialog=object), onyx21=u)
        spec = importlib.util.spec_from_file_location('living60_under_test', SKIN / 'scripts/living60.py')
        sut = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, fake), mock.patch.object(sys, 'path', [str(SKIN / 'scripts')] + sys.path), mock.patch.object(sys, 'argv', ['living60.py']):
            spec.loader.exec_module(sut)
        self.props, self.drawn = props, []
        sut.ridge60 = types.SimpleNamespace(draw=lambda *a: self.drawn.append(a) or True)
        return sut, sut.Film(kodi)

    def write(self, name, part):
        stamp = lambda t: '%02d:%02d:%02d,000' % (t // 3600, t // 60 % 60, t % 60)
        self.path = self.path.with_name(name)
        at = [t for t in range(60, self.LAST + 1, 6) if not 3000 < t < 3060]
        self.path.write_text('\n\n'.join('%d\n%s --> %s\n%s' % (n, stamp(t), stamp(t + 3), 'משפט מספר %d' % n if n <= len(at) * part else 'Sentence number %d' % n)
                                         for n, t in enumerate(at, 1)) + '\n', encoding='utf-8')

    def see(self, sut, film):
        if film.refresh():
            sut.landscape(film, (0, 0, 0))
        sut.moment(film, set())
        return {k: self.props.get('living.' + k, '') for k in ('slot', 'ready', 'end', 'after', 'break', 'skip')}

    def test_a_part_of_a_translation_says_nothing_about_the_end_or_the_quiet_moments(self):
        with tempfile.TemporaryDirectory() as folder:
            sut, film = self.player(folder)
            self.props['ai_subs.live_translate_active'] = '1'
            for name, part in (('Some.Film.a.he.srt', .1), ('Some.Film.b.he.srt', .5), ('Some.Film.a.he.srt', .85), ('Some.Film.b.he.srt', .97)):
                self.write(name, part)
                now = self.see(sut, film)
                self.assertTrue(film.partial, part)
                self.assertEqual((now['ready'], now['end'], now['after'], now['break'], now['skip']), ('1', '', '', '', ''), part)
            self.assertEqual(len(self.drawn), 1, 'the picture of the film is drawn once: a new part changes words, not times')
            sut.film = lambda: film
            for press in ('stop', 'skip', 'after'):
                self.notes.clear()
                getattr(sut, press)()
                self.assertEqual(self.notes, [sut.WAIT], press)
            self.props.pop('ai_subs.live_translate_active')
            self.write('Some.Film.he.srt', 1)
            now = self.see(sut, film)
            self.assertFalse(film.partial)
            self.assertTrue(now['end'], 'the whole film is in')
            self.assertAlmostEqual(film.story, self.LAST + 3, delta=5)
            self.assertTrue(now['break'], 'and the real quiet minute is found')

    def test_a_translation_that_stopped_half_way_does_not_end_the_story_there(self):
        with tempfile.TemporaryDirectory() as folder:
            sut, film = self.player(folder)
            for part in (.8, .91, .97):
                self.write('Some.Film.b.he.srt', part)
                now = self.see(sut, film)
                self.assertFalse(film.partial, 'nothing more is coming')
                self.assertTrue(now['end'])
                self.assertAlmostEqual(film.story, self.LAST + 3, delta=5, msg=part)

    def test_the_recap_of_a_part_reads_every_line_until_now(self):
        """Eight minutes that were not reached yet are told too, in the language they came in."""
        with tempfile.TemporaryDirectory() as folder:
            sut, film = self.player(folder)
            self.props['ai_subs.live_translate_active'] = '1'
            self.write('Some.Film.b.he.srt', 1)
            blocks = self.path.read_text(encoding='utf-8').split('\n\n')
            blocks[300:350] = [b.rsplit('\n', 1)[0] + '\nNot reached %d' % n for n, b in enumerate(blocks[300:350])]
            self.path.write_text('\n\n'.join(blocks), encoding='utf-8')
            film.refresh()
            self.assertTrue(film.partial)
            self.assertEqual(len(sut.told_in(film)), len(blocks))

    def test_a_finished_hebrew_file_is_read_as_before_whatever_else_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            sut, film = self.player(folder)
            self.props['ai_subs.live_translate_active'] = '1'   # another film's translation
            self.write('Some.Film.he.srt', .8)
            now = self.see(sut, film)
            self.assertFalse(film.partial)
            self.assertTrue(now['ready'])
            self.assertEqual(sut.told_in(film), film.rows)

    def test_the_source_file_alone_opens_no_hebrew_tool(self):
        with tempfile.TemporaryDirectory() as folder:
            sut, film = self.player(folder)
            self.write('Some.Film.srt', 0)
            self.assertEqual(self.see(sut, film), dict.fromkeys(('slot', 'ready', 'end', 'after', 'break', 'skip'), ''))


class Welcome(unittest.TestCase):
    """The real functions, with a clock that jumps a quarter of a second at a time."""
    START, MODAL, VIDEO, TITLE = 'Window.IsActive(home)', 'System.HasActiveModalDialog', 'Player.HasVideo', '!String.IsEmpty(Control.GetLabel(9809))'

    def play(self, state=lambda t: {}, old=False, times=1, during=None):
        """state(t): what the screen is like t seconds after the start. Returns when the window came, and every second trailers were held."""
        source = text(SKIN / 'scripts/living60.py')
        part = source[source.index('def hello():'):source.index('# ------------------------------------------------------------------ a title for a friend')]
        test = self
        self.props, self.settings, self.shown, self.held, self.looks, self.t = {}, set(), [], [], [], 0
        base = {self.START: True, self.MODAL: False, self.VIDEO: False, self.TITLE: True, 'home trailer': False, 'same': True}
        now = lambda: dict(base, **state(self.t))

        class Hello:
            def __init__(self, *a):
                self.old = old

            def doModal(self):
                test.shown.append(test.t)
                test.assertEqual(test.props.get('living.hold'), '1', 'nothing starts while the window opens')

        def wait(n):
            self.t += n
            if self.props.get('living.hold'):
                self.held.append(self.t)
            if during:
                during(self.t)
            return False

        def vis(what):
            m = re.search(r'HasSetting\((\w+)\)', what)
            return m[1] in self.settings if m else now()[what]

        def prop(name):
            return ('x' if now()['home trailer'] else '') if name == 'povil.tr.on' else self.props.get(name, '')
        u = types.SimpleNamespace(allowed=lambda: True, same=lambda: now()['same'], tr=lambda n: n, mon=types.SimpleNamespace(waitForAbort=wait),
                                  home=types.SimpleNamespace(clearProperty=lambda k: self.props.pop(k, None)))

        def change(name, quiet):
            self.assertEqual(self.props.get('living.hold'), '1', 'and none until the look before is back')
            self.looks.append((name, quiet))
        self.space = dict(u=u, os=os, time=time, Hello=Hello, call=lambda what: self.settings.update(re.findall(r'SetBool\((\w+)\)', what)),
                          p=prop, setp=self.props.__setitem__, xbmc=types.SimpleNamespace(sleep=lambda n: None), vis=vis)
        exec(part, self.space)
        with mock.patch.dict(sys.modules, look60=types.SimpleNamespace(change=change)):
            for _ in range(times):
                self.space['hello']()
        self.assertEqual(self.props, {}, 'nothing is left behind')
        return self.shown

    def test_home_asks_at_every_opening_and_one_window_comes(self):
        """A second one starts while the first waits, a third after the answer."""
        self.assertEqual(self.play(times=2, during=lambda t: self.space['hello']() if t == 1.25 else None), [6])

    def test_the_answer_brings_the_look_before(self):
        self.play(old=True)
        self.assertEqual(self.looks, [('classic', False)])
        self.play()
        self.assertEqual(self.looks, [])
        self.assertIn('LivingHello', self.settings)

    def test_the_home_s_trailers_do_not_keep_the_window_away(self):
        """Trailers are on for everybody and start after one second at rest; the window waits for six quiet ones."""
        self.assertEqual(self.play(lambda t: {self.VIDEO: True, 'home trailer': True}), [6], 'a trailer of the home')
        self.assertEqual(self.play(lambda t: {self.VIDEO: True}), [], 'a film somebody watches')
        self.assertEqual(self.held, [])

    def test_trailers_wait_only_while_the_seconds_are_counted(self):
        self.assertEqual(self.play(lambda t: {self.TITLE: False}), [15], 'a home that shows no title: an empty tab, no connection')
        self.assertEqual(self.play(lambda t: {self.START: t < 4}), [], 'the viewer went on to a list')
        self.assertLessEqual(max(self.held), 4.25)
        self.assertEqual(self.play(lambda t: {self.MODAL: t < 30}), [35.75], 'a message of the Wizard')
        self.assertGreater(min(self.held), 30)
        self.assertEqual(self.play(lambda t: {'same': t < 3}), [], 'another skin or profile')

    def test_a_failure_leaves_nothing_behind(self):
        def broken(t):
            if t > 2:
                raise RuntimeError
            return {}
        with self.assertRaises(RuntimeError):
            self.play(broken)
        self.assertEqual(self.props, {})

    def test_the_trailers_know(self):
        for folder, names in ((XML, ('hold', 'look')), (CLASSIC / 'xml', ('look',))):
            timers = {t.findtext('name'): t.findtext('start') for t in ET.parse(folder / 'Timers.xml').getroot().iter('timer')}
            parts = timers['povil_trailer'].split(' + ')
            for name in names:
                self.assertIn('String.IsEmpty(Window(home).Property(living.%s))' % name, parts[-2:])
            self.assertTrue(timers['povil_trailer_stop'].endswith(' | !String.IsEmpty(Window(home).Property(living.look))]'), 'a switch of the look stops one')
        self.assertNotIn('living.hello', text(XML / 'Timers.xml'))

    def test_the_cards_stand_in_the_middle(self):
        tree = ET.parse(SKIN / 'resources/skins/Default/1080i/LivingHello60.xml')
        cards = [c for c in tree.iter('control') if (c.findtext('texture') or '').endswith('living/card.png')]
        self.assertEqual(len(cards), 3)
        left = min(int(c.findtext('left')) for c in cards)
        right = max(int(c.findtext('left')) + int(c.findtext('width')) for c in cards)
        self.assertLessEqual(abs(left + right - 1920), 2)


if __name__ == '__main__':
    unittest.main()
