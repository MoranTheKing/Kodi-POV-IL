"""Onyx 3.0: the living look. The home is one hall: the row on stage stands in the middle of the screen, drawn as slabs
around its chosen title, and the real lists behind it are invisible engines (keys, content, clicks). The look before it
ships beside it (looks/classic), one press away. What each test keeps was found on a real Kodi 21 screen.
"""
import ast
import importlib.util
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


class SubtitleFile(unittest.TestCase):
    def test_a_name_without_a_file_does_not_read_six_folders_every_few_seconds(self):
        with tempfile.TemporaryDirectory() as folder:
            fake = dict(xbmc=types.SimpleNamespace(), xbmcvfs=types.SimpleNamespace(translatePath=lambda n: folder))
            spec = importlib.util.spec_from_file_location('subs60_under_test', SKIN / 'scripts/subs60.py')
            sut = importlib.util.module_from_spec(spec)
            with mock.patch.dict(sys.modules, fake):
                spec.loader.exec_module(sut)
            reads, now = [], [1000.0]
            real, name = os.scandir, ['A.Film.2024.1080p.WEB']
            sut.shown = lambda: name[0]
            with mock.patch.object(sut.os, 'scandir', lambda f: reads.append(f) or real(f)), mock.patch.object(sut.time, 'monotonic', lambda: now[0]):
                for _ in range(10):
                    self.assertIsNone(sut.loaded(Path(folder)))
                    now[0] += 4
                self.assertEqual(len(reads), 6)
                (Path(folder) / 'A.Film.2024.1080p.WEB.he.srt').write_text('x')
                now[0] += 30
                self.assertEqual(sut.loaded(Path(folder)).name, 'A.Film.2024.1080p.WEB.he.srt', 'it is looked for again after a minute')
                name[0] = 'Another.Film.2023.720p'
                (Path(folder) / 'Another.Film.2023.720p.srt').write_text('x')
                self.assertEqual(sut.loaded(Path(folder)).name, 'Another.Film.2023.720p.srt', 'another subtitle is looked for at once')


class Welcome(unittest.TestCase):
    def test_home_asks_at_every_opening_and_one_window_comes(self):
        """The real function, with a clock that jumps: a second one starts while the first waits, a third after the answer."""
        source = text(SKIN / 'scripts/living60.py')
        part = source[source.index('def hello():'):source.index('# ------------------------------------------------------------------ a title for a friend')]
        props, settings, shown, asked = {}, set(), [], []

        class Hello:
            old = True

            def __init__(self, *a):
                pass

            def doModal(self):
                shown.append(1)
        waits = []

        def wait(n):
            waits.append(n)
            if len(waits) == 5:
                space['hello']()
            return False
        u = types.SimpleNamespace(allowed=lambda: True, same=lambda: True, count=lambda n: 10, tr=lambda n: n, mon=types.SimpleNamespace(waitForAbort=wait),
                                  home=types.SimpleNamespace(clearProperty=lambda k: props.pop(k, None)))
        def call(what):
            settings.update(re.findall(r'SetBool\((\w+)\)', what))
            asked.append(what)
        space = dict(u=u, os=os, time=time, Hello=Hello, call=call, p=lambda k: props.get(k, ''), setp=props.__setitem__,
                     xbmc=types.SimpleNamespace(sleep=lambda n: None),
                     vis=lambda c: 'Window.IsActive' in c or any('HasSetting(%s)' % x in c for x in settings))
        exec(part, space)
        space['hello']()
        space['hello']()
        self.assertEqual(len(shown), 1)
        self.assertEqual(props, {})
        self.assertIn('RunScript(special://skin/scripts/look60.py,classic,say)', asked, 'and it answers the viewer who chose the look before')


if __name__ == '__main__':
    unittest.main()
