"""Onyx 3.0: the living look. The home is one hall: the row on stage stands in the middle of the screen, drawn as slabs
around its chosen title, and the real lists behind it are invisible engines (keys, content, clicks). The look before it
ships beside it (looks/classic), one press away. What each test keeps was found on a real Kodi 21 screen.
"""
import ast
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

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
        self.assertIn("MODELS = (('gemini-3-flash-preview', ", source)
        self.assertNotRegex(source, r'AIza[0-9A-Za-z_-]{10}', 'no key of ours')
        other = ''.join(text(f) for folder in ('service.subtitles.kodipovilai', 'plugin.program.kodipovilwizard')
                        for f in (ROOT / folder).rglob('*.py'))
        self.assertNotIn("'gemini-3-flash-preview'", other)


if __name__ == '__main__':
    unittest.main()
