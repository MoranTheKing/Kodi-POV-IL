"""The home since the characters step out of the picture: one film fills a window in the wall, and whoever stands in it reaches
over its frame. deep62.py tells the windows where the free side is and what of the text fits there; the lists behind it are
the ones of the look before (looks/onyx3.zip, one press away). What each test keeps was found on a real Kodi 21 screen.
"""
import importlib.util
import json
import math
import re
import sys
import tempfile
import types
import unittest
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from onyx_looks import holds, LOOKS, moves, of_the_look_before, opened, when
from test_onyx_start import Kodi

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / 'skin.povil.onyx'
BEFORE = opened('onyx3')
WINDOWS = SKIN / 'resources/skins/Default/1080i'
DRAWN = SKIN / 'media/povil/deep'
RICH = '[!Skin.HasSetting(Onyx2LowMotion) + String.IsEmpty(Window(home).Property(studio.eco))]'
ROWS = {'movies': range(5011, 5018), 'tv': range(5021, 5028), 'israeli': range(5031, 5034), 'live': range(5041, 5044),
        'kids': range(5051, 5057), 'favourites': range(5061, 5069), 'hub': range(5091, 5100), 'continue': range(5101, 5104)}

bytecode = mock.patch.object(sys, 'dont_write_bytecode', True)


def setUpModule():
    bytecode.start()


def tearDownModule():
    bytecode.stop()


def text(path):
    return path.read_text(encoding='utf-8')


def ours():
    """Every window and script of the skin that is in use while this look is on."""
    for folder, kinds in (('xml', '.xml'), ('resources', '.xml'), ('scripts', '.py .json')):
        for path in sorted((SKIN / folder).rglob('*')):
            if path.is_file() and path.suffix and path.suffix in kinds:
                yield path


def spelled(condition):
    """A condition with the names in it written out, as Kodi does it when it reads the skin."""
    if not hasattr(spelled, 'names'):
        spelled.names = {e.get('name'): e.text for path in (SKIN / 'xml').glob('*.xml') for e in ET.parse(path).getroot().iter('expression')}
    while '$EXP[' in condition:
        condition = re.sub(r'\$EXP\[(\w+)\]', lambda m: '[%s]' % spelled.names[m[1]], condition)
    return condition


def number(control, tag):
    return int(control.findtext(tag) or 0)


class Home(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = ET.parse(SKIN / 'xml/Home.xml').getroot()
        cls.before = ET.parse(BEFORE / 'xml/Home.xml').getroot()
        cls.parent = {c: p for p in cls.home.iter() for c in p}
        cls.ids = {c.get('id'): c for c in cls.home.iter('control') if c.get('id')}

    def test_every_hidden_question_has_its_answer(self):
        """A picture nobody sees answers a question once a frame; one that is asked and is not there is always false."""
        for path in (SKIN / 'xml/Home.xml', SKIN / 'xml/DialogVideoInfo.xml', SKIN / 'xml/View_POVIL.xml'):
            source = text(path)
            there = set(re.findall(r'<control\b[^>]*\bid="(8[67]\d{4})"', source))
            asked = set(re.findall(r'Control\.IsVisible\((87\d{4})\)', source))
            if path.name == 'Home.xml':
                asked |= set(re.findall(r'Control\.IsVisible\((87\d{4})\)', text(SKIN / 'xml/Includes_POVIL_Home.xml')))
                self.assertGreater(len(asked), 200)
                for other in ('View_POVIL.xml', 'View_POVIL_List.xml', 'View_502_Panel.xml', 'DialogVideoInfo.xml', 'MyPVRChannels.xml'):          # (its variables serve these too, and there the questions have numbers of their own)
                    there |= set(re.findall(r'<control\b[^>]*\bid="(8[67]\d{4})"', text(SKIN / 'xml' / other)))
            self.assertEqual(asked - there, set(), path.name)
            self.assertNotIn('$EXP[Lv', source)

    def test_every_condition_with_a_name_exists(self):
        """Kodi writes nothing in the place of a name it does not know, and says nothing."""
        spelled('')
        for path in [*(SKIN / 'xml').glob('*.xml'), *WINDOWS.glob('*.xml')]:
            self.assertEqual(set(re.findall(r'\$EXP\[([^\]]*)\]', text(path))) - set(spelled.names), set(), path.name)
            for e in ET.parse(path).getroot().iter():
                self.assertFalse('$EXP[' in (e.text or '') and e.tag not in ('visible', 'enable', 'selected', 'usealttexture', 'expression'), (path.name, e.tag, 'here Kodi does not write names in'))
                self.assertEqual([k for k, v in e.attrib.items() if '$EXP[' in v and k != 'condition'], [], (path.name, e.tag))
        self.assertNotIn('$EXP[', text(SKIN / 'xml/Timers.xml'), 'a clock is not read together with the names')

    def test_every_variable_that_is_asked_for_exists(self):
        named = {v.get('name') for path in (SKIN / 'xml').glob('*.xml') for v in ET.parse(path).getroot().iter('variable')}
        for path in [*(SKIN / 'xml').glob('*.xml'), *WINDOWS.glob('*.xml')]:
            asked = set(re.findall(r'\$(?:ESC)?VAR\[((?:Lv|Deep)\w+)', text(path)))
            self.assertEqual(asked - named, set(), path.name)

    def test_no_id_is_used_twice(self):
        for path in (SKIN / 'xml/Home.xml', SKIN / 'xml/DialogVideoInfo.xml'):
            ids = [c.get('id') for c in ET.parse(path).getroot().iter('control') if c.get('id')]
            self.assertEqual({i for i in ids if ids.count(i) > 1}, set(), path.name)

    def test_nothing_a_viewer_could_press_is_gone(self):
        def actions(root):
            # (the Wizard's scripts are started by a script of the skin's own, which knows where the Wizard is: povil_wizard.py)
            return {re.sub(r'\s+', ' ', n.text or '').replace('RunScript(special://home/addons/plugin.program.kodipovilwizard/', 'RunScript(special://skin/scripts/povil_wizard.py,')
                    for t in ('onclick', 'onload', 'onunload', 'onback', 'onfocus') for n in root.iter(t)}
        # the surprise falls through the films now, the wall of everything watched became a mosaic, five cards stand where nine slabs did
        replaced = {'RunScript(special://skin/scripts/living60.py,pick,movie)', 'RunScript(special://skin/scripts/living60.py,pick,tvshow)',
                    'RunScript(special://skin/scripts/living60.py,wall)', 'RunScript(special://skin/scripts/look60.py,living)',
                    '9000'}                               # (Back from a button: the bar itself then, the tab one stands on since 5.0.1)
        replaced |= {'Control.Move($VAR[LvCur],%d)' % n for n in (-4, -3, 3, 4)} | {'SetProperty(povil.touchmap,1,home)'}         # (the rules for a finger: a child has others, test_onyx_touch.py)
        self.assertEqual(actions(self.before) - actions(self.home) - replaced, set())
        for now in ('dive,movie', 'dive,tvshow', 'duel,movie', 'duel,tvshow', 'guess', 'mosaic', 'puzzle'):
            self.assertIn('RunScript(special://skin/scripts/inf62.py,%s)' % now, actions(self.home))
        buttons = {c.get('id') for c in self.before.iter('control') if c.get('type') in ('button', 'togglebutton') and c.get('id')}
        self.assertEqual({i for i in buttons - set(self.ids) if not i.startswith('86')}, set())

    def test_the_rows_kept_what_is_in_them_and_where_the_keys_lead(self):
        def ways(root, rid):
            row = root.find(".//control[@id='%d']" % rid)
            return {t: [(re.sub(r'Control\.IsVisible\(87\d+\)|\s', '', n.get('condition') or ''), n.text) for n in row.findall(t)]
                    for t in ('onup', 'ondown', 'onclick')}
        for rows in ROWS.values():
            for rid in rows:
                with self.subTest(rid):
                    a, b = (r.find(".//control[@id='%d']/content" % rid) for r in (self.home, self.before))
                    self.assertEqual((a.text, a.attrib), (b.text, b.attrib))
                    now, then = ways(self.home, rid), ways(self.before, rid)
                    self.assertEqual(now['onclick'], then['onclick'])
                    self.assertTrue(now['onup'] and (now['ondown'] or not then['ondown']), '(Onyx 5.0.1: tab, row, its buttons, next row. Every press is walked through in test_onyx5_arrows.py)')

    def test_a_pointer_finds_the_cards_and_nothing_else_opens_by_itself(self):
        """Passing over a button gives it the focus: what opens a row must be pressed."""
        cards = {8602: -2, 8603: -1, 8605: 1, 8606: 2}
        for i, step in cards.items():
            card = self.ids[str(i)]
            self.assertEqual([n.text for n in card.findall('onclick')], ['SetFocus($VAR[LvCur])', 'Control.Move($VAR[LvCur],%d)' % step])
            left, right = number(card, 'left'), number(card, 'left') + number(card, 'width')
            self.assertTrue(right <= 640 or left >= 1280, 'the film in the middle belongs to the list itself: open, long press, wheel')
        for i in (8596, 8597, 8609):
            self.assertEqual(self.ids[str(i)].findall('onfocus'), [], i)
            does = [(n.get('condition') or '', n.text) for n in self.ids[str(i)].findall('onclick')]
            self.assertEqual({t for _c, t in does} - {'SetFocus($VAR[%s])' % n for n in ('LvNextId', 'LvPrevId', 'LvCur', 'F5strip')}, set(), i)
            # (5.0.1: the line under a row leads to its buttons, and theirs to the next row: one press, one way)
            self.assertEqual(len(does), 1 if i == 8597 else 2, i)
            if len(does) == 2:
                self.assertEqual(len([c for c, _t in does if c.startswith('!Control.IsVisible(')]), 1, i)

    def test_the_rows_are_away_while_one_film_fills_the_window(self):
        """Their lists lay behind the big window, and a pointer on its way from the tabs to the buttons opened them."""
        top = 'Control.IsVisible(870093)'
        self.assertEqual(self.ids['870093'].findtext('visible'), '!String.IsEqual(Window(home).Property(living.state),row)')
        for rows in ROWS.values():
            for rid in rows:
                away = [a for a in self.ids[str(rid)].findall('animation') if a.get('effect') == 'slide' and a.get('condition') == top]
                self.assertEqual([a.get('end') for a in away], ['0,2000'], rid)


class Secret(unittest.TestCase):
    """The viewer asked not to be told about episodes they have not seen: then no window does."""
    RULE = 'Skin.HasSetting(StudioPrivacy)'

    @classmethod
    def setUpClass(cls):
        cls.home = ET.parse(SKIN / 'xml/Home.xml').getroot()
        cls.said = {v.get('name'): [(x.get('condition') or '', x.text or '') for x in v.iter('value')]
                    for v in ET.parse(SKIN / 'xml/Includes_POVIL_Home.xml').getroot().iter('variable')}

    def test_the_home_looks_at_the_row_and_not_at_what_has_the_focus(self):
        """While a button is chosen ListItem is empty, and a rule that asks it would let the story through."""
        asked = [c for c in self.home.iter('control') if c.get('description') == 'RgSecret']
        self.assertEqual(len(asked), 1)
        rule = asked[0].findtext('visible')
        self.assertTrue(rule.startswith(self.RULE + ' + '))
        self.assertNotIn('[ListItem.', rule)
        self.assertNotRegex(rule, r'[(,]ListItem\.')
        for tab in ('tv', 'israeli', 'kids', 'favourites', 'hub', 'continue'):
            for row in ROWS[tab]:
                with self.subTest(row=row):
                    self.assertRegex(rule, r'String\.IsEqual\(Container\(%d\)\.ListItem\.DBType,episode\) \+ !Integer\.IsGreater\(Container\(%d\)\.ListItem\.PlayCount,0\)' % (row, row))
        key = 'Control.IsVisible(%s)' % asked[0].get('id')
        when, told = self.said['POVIL_HeroPlot'][0]
        self.assertTrue(when.startswith('[%s + ' % self.RULE) and when.endswith('] | ' + key), when)
        self.assertEqual(told, 'התקציר מוסתר כדי למנוע ספוילרים')
        self.assertIn((key, ''), self.said['DeepEp'])
        self.assertEqual(self.said['DeepEpRaw'][0], (key, '*$VAR[POVIL_HeroEpisode]'))
        named = [c for c in self.home.iter('label') if 'POVIL_HeroEpisode' in (c.text or '')]
        self.assertEqual(named, [])

    def test_the_page_of_an_episode_shows_no_still_until_it_is_asked_to(self):
        root = ET.parse(SKIN / 'xml/DialogVideoInfo.xml').getroot()
        parent = {c: p for p in root.iter() for c in p}
        stills = [c for c in root.iter('control') if 'StudioCoverthumb' in (c.findtext('texture') or '')]
        self.assertTrue(stills)
        for c in stills:
            above = []
            while c in parent:
                above += [v.text or '' for v in c.findall('visible')]
                c = parent[c]
            with self.subTest(still=above):
                self.assertTrue(any(self.RULE in v and 'studio.reveal' in v for v in above))


class Reading(unittest.TestCase):
    """A script that asks for a label, or for a variable of the skin, makes Kodi work it out beside the screen, which works it out at the
    same moment. Nothing in Kodi keeps the two apart: Kodi 22 fell over it within a minute of many questions, and once by itself. A text box
    keeps what was drawn last, so the screen writes there what the scripts have to know, and they only read."""
    BOXES = {'7770', '9817', '871011'}

    def test_no_script_makes_kodi_work_out_a_label(self):
        asked = set()
        for path in [*(SKIN / 'scripts').rglob('*.py'), *(p for look in LOOKS for p in opened(look).rglob('*.py'))]:
            if 'povil_menu' in path.parts:         # the Wizard's own modules: they ask three times a trailer, once the screen has stood still
                continue
            source = text(path)
            self.assertNotRegex(source, r'''(?:[Gg]et|[Ll]abel)\w*\(\s*f?['"][^'"\n]*\$VAR\[''', path)
            self.assertNotIn('Control.GetLabel(%', source, path)
            for m in re.finditer(r'Control\.GetLabel\((\d+)', source):
                line = source[source.rfind('\n', 0, m.start()) + 1:source.find('\n', m.start())]
                if m[1] in self.BOXES:
                    asked.add(m[1])
                else:           # a condition is safe: Kodi waits for the screen before it answers one
                    self.assertRegex(line, r"(?:vis|getCondVisibility)\('[^']*Control\.GetLabel\(%s\)" % m[1], path)
        self.assertEqual(asked, self.BOXES)

    def test_scripts_ask_only_for_what_kodi_knows(self):
        """A name Kodi does not know is simply false, so what is asked with a "not" is always true: the resting screen would open over a question, or over a code that is being typed."""
        known = {'HasActiveModalDialog', 'HasVisibleModalDialog', 'HasNetwork', 'HasAddon', 'HasPVRAddon', 'HasMediaDVD', 'HasMediaAudioCD', 'HasLocks', 'HasLoginScreen', 'HasShutdown', 'HasCMS', 'HasHiddenInput'}
        for path in ours():
            if path.suffix == '.py':
                self.assertLessEqual(set(re.findall(r'System\.(Has\w+)', text(path))), known, path.name)

    def test_the_line_is_written_wherever_the_stage_stands(self):
        there = 0
        for path in [*(SKIN / 'xml').glob('*.xml'), *WINDOWS.glob('*.xml')]:
            for group in ET.parse(path).getroot().iter():
                now = [c for c in group if c.tag == 'control' and c.get('id') == '7760']
                line = [c for c in group if c.tag == 'control' and c.get('id') == '7770']
                self.assertEqual(len(now), len(line), path.name)
                for a, b in zip(now, line):
                    there += 1
                    self.assertEqual((b.get('type'), b.findtext('enable'), b.find('visible')), ('textbox', 'false', None), path.name)
                    parts = b.findtext('label').split('\u00a6')
                    self.assertEqual((len(parts), parts[0]), (7, a.findtext('label')), path.name)
                    self.assertEqual(bool(parts[5]), bool(parts[6]), path.name)
        self.assertGreaterEqual(there, 13)

    def test_every_look_writes_the_key_of_the_ratings(self):
        for path in (SKIN / 'xml/Home.xml', *(opened(look) / 'xml/Home.xml' for look in LOOKS)):
            ids = {c.get('id'): c for c in ET.parse(path).getroot().iter('control')}
            self.assertEqual(ids['9817'].get('type'), 'textbox', path)
            self.assertEqual(ids['9817'].findtext('label'), ids['9807'].findtext('label'), path)

    def test_what_the_wizard_asks_for_at_every_trailer_is_a_text_box_too(self):
        source = text(SKIN.parent / 'plugin.program.kodipovilwizard/resources/libs/trailers.py')
        asked = set(re.findall(r'^(?:HERO|PLOT)_LABEL = (\d+)', source, re.M))
        self.assertEqual((asked, len(re.findall(r"getInfoLabel\('Control\.GetLabel\(%d\)' % \w+_LABEL\)", source))), ({'9809', '9811'}, 3))
        for folder in (SKIN, *map(opened, LOOKS)):
            for name in ('Home.xml', 'View_POVIL.xml'):
                path = folder / 'xml' / name
                if not path.exists():       # an older look takes it from the one after it
                    self.assertNotEqual((folder, name), (SKIN, name))
                    continue
                boxes = {c.get('id'): c for c in ET.parse(path).getroot().iter('control') if c.get('id') in asked}
                self.assertEqual(set(boxes), asked, path)
                for c in boxes.values():
                    self.assertEqual((c.get('type'), c.findtext('autoscroll')), ('textbox', 'false'), path)


class Guests(unittest.TestCase):
    """The windows in which the add-ons search for sources and list them. look60.py puts ours in only when the add-on fills everything they show; otherwise it takes away
    the ones that are there. The windows of the look before pass that gate with the add-ons of today, so what the new ones ask for is measured against them."""
    @classmethod
    def setUpClass(cls):
        cls.look = script('look60', xbmc=mock.MagicMock(), xbmcgui=mock.MagicMock(), xbmcvfs=mock.MagicMock())

    def test_the_new_ones_ask_the_add_on_for_nothing_new(self):
        before = sorted(p for p in (BEFORE / 'resources/guests').rglob('*.xml') if p.stat().st_size)     # (an empty one: that look leaves the window as the add-on has it, test_onyx_subtitles.py)
        self.assertEqual(sorted(p.name for p in before), ['progress_media.xml', 'source_progress.xml', 'source_results.xml', 'sources_info.xml', 'sources_results.xml'])
        for old in before:
            new = SKIN / 'resources/guests' / old.parent.name / old.name
            also = {'source_progress.xml': 'umbrella.title', 'source_results.xml': 'umbrella.clearlogo'}.get(old.name, '')         # (Umbrella 6.8.04 fills these as well)
            self.assertTrue(self.look.fits(str(new), str(old), also), (old.parent.name, old.name))

    def test_what_an_add_on_does_not_fill_is_not_shown(self):
        import tempfile
        with tempfile.TemporaryDirectory() as root:
            theirs, new = Path(root, 'theirs.xml'), Path(root, 'ours.xml')
            theirs.write_text('<window><control type="list" id="2000"/><label>$INFO[Window.Property(pov.title)]</label></window>', encoding='utf-8')
            for body, code, good in (('<control type="list" id="2000"/>$INFO[Window.Property(pov.title)]', 'self.getControl(2000)', True),
                                     ('<control type="list" id="2000"/>$INFO[Window.Property(pov.title)]<control type="textbox" id="7770"/>$INFO[Window(home).Property(d.col)]', '', True),
                                     ('<control type="list" id="2000"/>$INFO[Window.Property(pov.other)]', '', False),
                                     ('<control type="list" id="2001"/>$INFO[Window.Property(pov.title)]', '', False),
                                     ('$INFO[Window.Property(pov.title)]', 'self.getControl(2000)', False)):
                new.write_text('<window>%s</window>' % body, encoding='utf-8')
                self.assertEqual(self.look.fits(str(new), str(theirs), code), good, body)


class Films(unittest.TestCase):
    """What the skin knows of the films and series, and the outlines of those that most people meet first."""
    def test_the_first_ones_step_out_without_any_network(self):
        folder, line = DRAWN / 'films', re.compile(r'^[LR][012][01][0-9A-F]{6}[0-9a-f][LR-]$')
        known = json.loads(text(folder / 'index.json'))
        self.assertGreater(len(known), 250)
        self.assertEqual([k for k, v in known.items() if not line.match(v) or not re.fullmatch('[A-Za-z0-9]{20,40}', k)], [])
        there = {p.stem for p in folder.glob('*.png')}
        out = {n for n in there if n + 's' in there}
        self.assertGreater(len(out), 80)
        self.assertEqual(there, out | {n + 's' for n in out}, 'each with its shadow')
        self.assertEqual([n for n in out if known.get(n, '000')[2] != '1'], [])
        self.assertEqual({p.suffix for p in folder.iterdir()}, {'.png', '.json'})

    def test_the_time_stands_only_behind_somebody(self):
        known, clock = (json.loads(text(DRAWN / 'films' / n)) for n in ('index.json', 'clock.json'))
        self.assertGreater(len(clock), 100)
        self.assertEqual([k for k, v in clock.items() if known.get(k, '000')[2] != '1' or not re.fullmatch(r'[LR][0-3]\d{2,4}|M\d{1,3}', v)], [])


class Waiting(unittest.TestCase):
    """A series is opened, and the add-on needs a second or five for its seasons: whoever stood on the home stays on the stage until they are here."""
    FOR = 'Window(home).Property(d.for)'

    def holds(self, condition, true):
        return holds(condition, true)

    def test_the_picture_one_came_from_stays_while_the_list_is_on_its_way(self):
        views = ET.parse(SKIN / 'xml/View_POVIL.xml').getroot()
        first = next(v for v in views.iter('variable') if v.get('name') == 'ListPic').find('value')
        self.assertEqual((first.text, first.get('condition')), ('$INFO[%s]' % self.FOR, '$EXP[ListWait]'))
        wait = spelled(first.get('condition'))
        items, empty, long, busy, runs, back = 'Integer.IsGreater(Container.NumItems,0)', 'String.IsEmpty(%s)' % self.FOR, 'Integer.IsGreater(Skin.TimerElapsedSecs(povil_list),1)', 'Window.IsActive(busydialog)', 'Skin.TimerIsRunning(povil_list)', 'ListItem.IsParentFolder'
        for true, stays in (((runs,), True), ((runs, busy), True), ((runs, long, busy), True), ((runs, long), False), ((items,), False), ((items, busy), False), ((runs, empty), False),
                            ((), True), ((long,), True),            # the clock does not run yet, and shows how long the list before took: whatever goes away now would not come back with the list
                            ((runs, back), False), ((runs, busy, back), False)):        # it is here, and there is nothing in it
            self.assertEqual(self.holds(wait, true), stays, true)
        self.assertTrue(self.holds(wait, (items, runs)), 'filled this very moment: what comes with the list comes with the next picture, not together with it')
        # it is here, in the plain view, and its add-on is about to ask for another
        plain, films, pov, clock, second = 'Control.IsVisible(50)', 'Container.Content(movies)', 'String.IsEqual(Container.PluginName,plugin.video.pov)', 'Skin.TimerIsRunning(povil_plain)', 'Integer.IsGreater(Skin.TimerElapsedSecs(povil_plain),0)'
        for true, stays in (((items, plain, films, pov), True), ((items, plain, films, pov, clock), True), ((items, plain, films, pov, clock, second), False), ((items, plain, films), False), ((items, plain, pov), False), ((items, films, pov), False), ((items, plain, films, pov, empty), False)):
            self.assertEqual(self.holds(wait, true), stays, true)
        # it runs from right to left, and still stands on its other end
        row, more, turned, moved = 'Control.IsVisible(51)', 'Integer.IsGreater(Container.NumItems,1)', 'String.IsEqual(Container.ListItemAbsolute(0).Property(povil_rtl),1)', 'Integer.IsGreater(Container.CurrentItem,1)'
        for true, stays in (((items, row, more, turned), True), ((items, row, more, turned, moved), False), ((items, row, more), False), ((items, row, turned), False), ((items, more, turned), False),
                            ((items, row, more, turned, 'String.IsEqual(Container.FolderPath,Window(home).Property(povil.rtl.view))'), False), ((items, row, more, turned, 'String.IsEqual(Container.FolderPath,Window(home).Property(povil.rtl.view.prev))'), False)):
            self.assertEqual(self.holds(wait, true), stays, true)
        timer = next(t for t in ET.parse(SKIN / 'xml/Timers.xml').getroot() if t.findtext('name') == 'povil_list')
        videos = 'Window.IsActive(videos)'
        for true, starts, stops in (((videos,), True, False), ((videos, items), False, True), ((), False, True), ((items,), False, True)):
            self.assertEqual((self.holds(timer.findtext('start'), true), self.holds(timer.findtext('stop'), true)), (starts, stops), true)
        for true, again in ((('Window.IsActive(busydialog)',), True), (('Window.IsActive(busydialognocancel)',), True), ((videos,), False)):
            self.assertEqual(self.holds(timer.findtext('reset'), true), again, 'between the end of "busy" and the list the wait is not over')

    def test_the_clock_of_the_plain_view(self):
        """It runs while such a list is shown plainly: for one second something else may come, and after that the viewer wants it so."""
        timer = next(t for t in ET.parse(SKIN / 'xml/Timers.xml').getroot() if t.findtext('name') == 'povil_plain')
        self.assertEqual(timer.find('start').get('reset'), 'true')
        true = ['Window.IsActive(videos)', 'Control.IsVisible(50)', 'Integer.IsGreater(Container.NumItems,0)', 'Container.Content(seasons)', 'String.IsEqual(Container.PluginName,plugin.video.umbrella)']
        for left in (None, *true):
            now = [t for t in true if t != left]
            self.assertEqual((self.holds(timer.findtext('start'), now), self.holds(timer.findtext('stop'), now)), (left is None, left is not None), left)
        plain = ET.parse(SKIN / 'xml/View_POVIL_List.xml').getroot()
        rows = next(c for c in plain.iter('control') if c.get('id') == '50')
        self.assertIn(('fade', '100', '0', '0', '$EXP[ListWait]', 'Conditional'), [(m['kind'], m['start'], m['end'], m['time'], a.get('condition'), when(a)) for a in rows.findall('animation') for m in moves(a)])

    def test_no_grey_page_behind_the_stage(self):
        """The page of a plain list is grey. Between two dark windows it would flash whenever a list comes or goes."""
        window = ET.parse(SKIN / 'xml/MyVideoNav.xml').getroot()
        self.assertEqual([i for i in window.find('controls').findall('include') if i.text == 'FullBackground'], [])
        pages = [c for c in window.iter('control') if 'FullBackground' in [i.text for i in c.findall('include')]]
        self.assertEqual([c.findtext('visible') for c in pages], ['!$EXP[ListStage]'])
        # the film's own page opens over the list: the stage goes then, and what is behind it may still not be seen
        stage, seen = spelled('$EXP[ListStage]'), spelled('$EXP[ListSeen]')
        true = ['Control.IsVisible(51)', 'Integer.IsGreater(Container.NumItems,0)']
        self.assertEqual((self.holds(stage, true), self.holds(seen, true)), (True, True))
        true.append('Window.IsActive(DialogVideoInfo.xml)')
        self.assertEqual((self.holds(stage, true), self.holds(seen, true)), (True, False))
        self.assertFalse(self.holds(stage, ['Control.IsVisible(50)', 'Integer.IsGreater(Container.NumItems,0)']), 'the plain list of another add-on has no stage, and keeps its page')
        # back from that page: every layer fades by itself, so a stage that comes up slowly shows its picture through its wall
        content = next(c for c in window.iter('control') if c.get('description') == 'Content')
        slow = [a for a in content.findall('animation') if (a.get('type') or a.text) == 'Visible']
        self.assertEqual([a.get('condition') for a in slow], ['!$EXP[ListStage]'])

    def test_the_seasons_come_when_there_is_room(self):
        view = next(c for c in ET.parse(SKIN / 'xml/View_502_Panel.xml').getroot().iter('control') if c.get('description') == 'Panel view')
        come = [a for a in view.findall('animation') if '$EXP[ListSeasons]' in (a.get('condition') or '')]
        self.assertEqual([(when(a), a.get('reversible'), m['start'], m['end']) for a in come for m in moves(a)], [('Conditional', 'false', '0', '100')])
        self.assertIn('Onyx2LowMotion', come[0].get('condition'), 'without movement there is nothing to wait for')
        self.assertGreaterEqual(int(moves(come[0])[0]['delay']), 150)
        self.assertIn(('100', '0', '0', '$EXP[ListWait]'), [(m['start'], m['end'], m['time'], a.get('condition')) for a in view.findall('animation') for m in moves(a)])

    def test_nothing_is_called_by_a_name_that_is_not_its_own(self):
        views = ET.parse(SKIN / 'xml/View_POVIL.xml').getroot()
        for name in ('ListName', 'ListLogo'):
            first = next(v for v in views.iter('variable') if v.get('name') == name).find('value')
            self.assertEqual((first.get('condition'), first.text), ('$EXP[ListWait]', None), name)
        for n in ('51', '55'):
            row = next(c for c in views.iter('control') if c.get('id') == n)
            up = [a for a in row.findall('animation') if a.get('condition') == '!$EXP[ListTurns]']
            self.assertEqual([(a.get('start'), a.get('end'), a.get('reversible')) for a in up], [('0', '100', 'false')])
            self.assertGreaterEqual(int(up[0].get('time')), 250)

    def test_the_words_come_after_the_stage(self):
        """Back from the seasons the stage needs half a second to its place. What is inside a hidden view is not asked, and does not know that it was away: so the view that goes is asked for a moment more, unseen."""
        views = ET.parse(SKIN / 'xml/View_POVIL.xml').getroot()
        for n in ('51', '55'):
            view = next(i for i in views.findall('include') if i.get('name') == 'View_%s_POVIL' % n).find('control')
            words = next(c for c in view.iter('control') if c.get('description') == 'on the stage')
            self.assertTrue(words.findtext('visible').startswith('Control.IsVisible(%s) + ' % n))
            shows = words.find('animation[@type="Visible"]/effect')
            self.assertGreaterEqual(int(shows.get('delay')), 200)
            away = view.find('animation[@type="Hidden"]/effect')
            self.assertEqual((away.get('start'), away.get('end')), ('100', '100'), 'nothing here may stay unseen')
            self.assertGreater(int(away.get('time')), 40)
            self.assertIn(('fade', '0', '0', '!Control.IsVisible(%s)' % n), [(a.get('effect'), a.get('end'), a.get('time'), a.get('condition')) for a in view.findall('animation')])

    def test_nothing_stays_unseen_when_the_list_is_filled(self):
        """Kodi fills a plugin's list after the window is there, and then shows what comes with it without taking back a "Hidden" that has run: such a thing is there, and nobody sees it."""
        views, waits = ET.parse(SKIN / 'xml/View_POVIL.xml').getroot(), 0
        wait = next(v for v in views.iter('variable') if v.get('name') == 'ListPic').find('value').get('condition')
        for c in views.iter('control'):
            if any('!' + wait in (v.text or '') and '| ' + wait not in (v.text or '') for v in c.findall('visible')):
                waits += 1
                self.assertEqual([a for a in c.findall('animation') if (a.get('type') or (a.text or '').strip()) == 'Hidden'], [], c.get('description'))
        self.assertGreaterEqual(waits, 4)

    def test_nothing_is_said_and_no_trailer_shows_before_there_is_a_list(self):
        views = ET.parse(SKIN / 'xml/View_POVIL.xml').getroot()
        first = next(v for v in views.iter('variable') if v.get('name') == 'ListPic').find('value').get('condition')
        words = [c for c in views.iter('control') if c.get('description') == 'on the stage']
        self.assertEqual(len(words), 2)
        for c in words:
            self.assertIn('!' + first, c.findtext('visible'))
        behind = re.findall(r'Player\.HasVideo \+ !String\.IsEmpty\(Window\(home\)\.Property\(povil\.tr\.on\)\)[^<"]*?povil\.tr\.opening\)\)(.{42})', text(SKIN / 'xml/View_POVIL.xml'))
        self.assertGreater(len(behind), 40)
        self.assertEqual({b[:42] for b in behind}, {' + Integer.IsGreater(Container.NumItems,0)'})

    def test_the_sign_that_it_is_coming_stands_below_the_stage(self):
        """Only in this look: in the two others there is no stage in a list."""
        group = ET.parse(SKIN / 'xml/DialogBusy.xml').getroot().find('controls/control')
        self.assertEqual((group.findtext('left'), group.findtext('top')), ('912', '492'), 'the middle of the screen everywhere else')
        slide = next(a for a in group.findall('animation') if a.get('effect') == 'slide')
        for true, down in (((), False), (('Window.IsActive(videos)',), True), (('Window.IsActive(videos)', 'Skin.HasSetting(LivingOnyx3)'), False), (('Window.IsActive(videos)', 'Skin.HasSetting(LivingClassic)'), False)):
            self.assertEqual(self.holds(slide.get('condition'), true), down, true)


class Drawings(unittest.TestCase):
    def test_everything_the_windows_ask_for_is_there(self):
        for path in ours():
            for name in set(re.findall(r'povil/(?:deep|inf|living)/[\w./]+\.(?:png|jpg)', text(path))):
                self.assertTrue((SKIN / 'media' / name).is_file(), '%s: %s' % (path.name, name))

    def test_an_own_place_is_whole(self):
        """A tab without a film shows an object of the skin's own: the empty hall, the hall with it, itself, and its shadow."""
        lines = json.loads(text(DRAWN / 'own/index.json'))
        source = ''.join(text(p) for p in ours())
        places = {p.stem for p in DRAWN.glob('o_*.jpg')}
        self.assertEqual(places, {'o_' + n for n in re.findall(r'deep/o_([a-z]+)\.jpg', source)}, 'asked for, and there')
        for name in places:
            self.assertRegex(lines[name], r'^[LR][012]1[0-9A-F]{6}[0-9a-f][LR-]$')
            for rel in ('own/%s.png' % name, 'own/%ss.png' % name):
                self.assertTrue((DRAWN / rel).is_file(), rel)
        self.assertEqual(set(lines), places)

    def test_nothing_is_carried_for_nothing(self):
        source = ''.join(text(p) for p in ours())
        spare = []
        for folder in ('deep', 'inf'):
            for path in sorted((SKIN / 'media/povil' / folder).glob('*.*')):
                if re.match(r'[of]_', path.name):      # (asked above)
                    continue
                series = re.sub(r'\d+$', '', path.stem)
                if 'povil/%s/%s' % (folder, path.name) not in source and not re.search(r'povil/%s/%s(?:%%|\$|\{)' % (folder, series), source) \
                        and not re.search(r'(?<![\w/])%s' % re.escape(path.name), source):
                    spare.append(path.name)
        self.assertEqual(spare, [])


class Motion(unittest.TestCase):
    """How Kodi takes an animation back when a control goes or comes half-way."""
    @staticmethod
    def kind(animation):
        return (animation.get('type') or animation.text or '').strip().lower()

    def windows(self):
        for path in ours():
            if path.suffix == '.xml' and 'guests' not in path.parts:
                yield path, ET.parse(path).getroot()

    def test_a_control_with_several_ways_to_come_is_never_left_off_the_screen(self):
        """Kodi turns round only the FIRST "Visible" animation; a first one that never runs lets the real ones end."""
        for path, root in self.windows():
            for control in root.iter('control'):
                ways = [a for a in control.findall('animation') if self.kind(a) == 'visible']
                if len(ways) < 2 or ways[0].get('condition') == 'false' or ways[0].get('reversible') == 'false':
                    continue
                plain = {re.sub(r'!?(?:%s|Control\.IsVisible\(870094\))|[\s+\[\]]' % re.escape(RICH), '', a.get('condition') or '') for a in ways}
                self.assertEqual((len(plain), len(ways)), (1, 2), '%s: %s' % (path.name, control.get('description') or control.get('id')))

    def test_everything_rests_when_nobody_touches_the_remote(self):
        """What breathes glides back to its place after forty seconds, and Kodi has nothing to draw. The resting screen is the one that goes on."""
        breathes = 0
        lists = [p for p in (SKIN / 'resources/guests').rglob('*.xml') if 'progress' not in p.name]
        for path in [*(SKIN / 'xml').glob('*.xml'), *WINDOWS.glob('*.xml'), *lists]:
            for a in ET.parse(path).getroot().iter('animation'):
                slow = [e for e in [a, *a.findall('effect')] if e.get('pulse') == 'true' and int(e.get('time') or 0) >= 4000]
                if not slow:
                    continue
                if path.name in ('InfRest.xml', 'Custom_LivingGallery.xml', 'MusicVisualisation.xml'):
                    self.assertNotIn('System.IdleTime(40)', a.get('condition') or '', path.name)
                else:
                    breathes += 1
                    self.assertRegex(a.get('condition') or '', r'!System\.IdleTime\((?:40|90)\)\]?$', path.name)
        self.assertGreater(breathes, 200)

    def test_a_control_has_one_way_to_go(self):
        """Of two "Hidden" animations that both ran, Kodi takes back only the first: the control comes again and stays unseen."""
        one = ('Skin.HasSetting(Onyx2LowMotion)', 'String.IsEmpty(Window(home).Property(studio.eco))', 'Player.HasVideo',
               'Control.IsVisible(870092)', 'Control.IsVisible(870093)')

        def apart(a, b):
            return a == '!' + b or b == '!' + a or any(p in x and '!' + p in y for x, y in ((a, b), (b, a)) for p in one)
        for path, root in self.windows():
            for control in root.iter('control'):
                ways = [re.sub(r'[\[\]\s]', '', a.get('condition') or 'true') for a in control.findall('animation') if self.kind(a) == 'hidden']
                both = [(a, b) for i, a in enumerate(ways) for b in ways[i + 1:] if not apart(a, b)]
                self.assertEqual(both, [], '%s: %s' % (path.name, control.get('description') or control.get('id')))


def script(name, **stand_ins):
    """A script of the skin, with stand-ins for Kodi's own modules."""
    spec = importlib.util.spec_from_file_location(name + '_under_test', SKIN / ('scripts/%s.py' % name))
    module = importlib.util.module_from_spec(spec)
    if 'xbmc' in stand_ins and not hasattr(stand_ins['xbmc'], 'executebuiltin'):
        stand_ins['xbmc'].executebuiltin = lambda *a: None          # (every Kodi has it, and ask62.py takes it at once)
    with mock.patch.dict(sys.modules, stand_ins), mock.patch.object(sys, 'path', [str(SKIN / 'scripts')] + sys.path):
        spec.loader.exec_module(module)
    return module


class Loop(unittest.TestCase):
    """The loop behind the stage, on a home that is nothing but a table of words: every moment is a line of the text box, a tenth of a second long."""
    def play(self, lines, about='{}', more='{}', bye=None, full=False, first=(), later=None, button=lambda n: '', front=lambda n: (10000, 9999), conditions=lambda c: False):
        import tempfile
        told, seen, said, clock = dict({'inf.seen': '1'}, **dict(first)), [], [], [100.]
        window = types.SimpleNamespace(getProperty=lambda k: told.get(k, ''), setProperty=lambda k, v: told.__setitem__(k, v), clearProperty=lambda k: told.pop(k, None))

        class Monitor:
            def abortRequested(self):
                return len(seen) >= len(lines)

            def waitForAbort(self, secs):
                if secs >= .05:
                    seen.append(dict(told))
                    if len(seen) == bye:
                        self.onNotification('xbmc', 'System.OnQuit', '{"exitcode": 0}')
                clock[0] += .1
                return self.abortRequested()

        class Later:
            fine, lights, cards, tall, old = False, {}, {}, [], []
            __init__ = want = look = card = stop = take = log = lambda *a, **k: None
        Later = later or Later
        with tempfile.TemporaryDirectory() as root:
            Later.root = Path(root)
            for name, content in (('index', about), ('more', more)):
                (Path(root) / (name + '.json')).write_text(content, encoding='utf-8')
            loop = script('deep62', xbmc=types.SimpleNamespace(getInfoLabel=lambda k: lines[min(len(seen), len(lines) - 1)] if k == 'Control.GetLabel(7770)' else button(len(seen)) if k == 'System.CurrentControlID' else '', getCondVisibility=conditions,
                                                               Monitor=Monitor, log=lambda t, level: said.append(t), LOGINFO=1, LOGWARNING=2, getGlobalIdleTime=lambda: 0),
                          xbmcgui=types.SimpleNamespace(Window=lambda n: window, getCurrentWindowId=lambda: front(len(seen))[0], getCurrentWindowDialogId=lambda: front(len(seen))[1]),
                          xbmcvfs=types.SimpleNamespace(translatePath=lambda p: root + '/'),
                          later62=types.SimpleNamespace(Later=Later, picture=None, LINE=re.compile(r'^[LR][012][01][0-9A-F]{6}[0-9a-f][LR-]$')))
            loop.time = types.SimpleNamespace(time=lambda: 1., monotonic=lambda: clock[0])
            with mock.patch.dict(sys.modules, xbmc=loop.xbmc), mock.patch.object(loop.os, 'makedirs', side_effect=OSError(28, 'full') if full else None):
                loop.main()
        return seen, said

    def test_it_ends_when_kodi_says_goodbye(self):
        """Kodi does not tell a script of a skin to stop: closing it took ten seconds longer, until the script was killed."""
        self.assertEqual(len(self.play([''] * 9, bye=3)[0]), 3)

    def test_a_device_that_is_full_still_gets_the_light(self):
        line = 'https://image.tmdb.org/t/p/w1280/good.jpg\u00a6\u00a6200|אחד\u00a6\u00a6\u00a6\u00a6'
        seen, said = self.play([line] * 4, json.dumps({'good': 'L000A0B0C3-'}), full=True)
        self.assertEqual((len(seen), said, seen[-1]['d.on'], seen[-1]['d.col']), (4, [], '1', 'FF0A0B0C'))

    def test_the_wait_is_over_when_the_window_is_there(self):
        """A button that has started a script does nothing until another window is in front."""
        closing = lambda n: (10000, 13000 if n < 3 or n > 7 else 9999)          # the one before has not quite gone when the button is pressed
        ring = lambda n: (10000, {4: 10138, 5: 10160}.get(n, 9999 if n < 8 else 13000))     # Kodi's own ring comes and goes
        for front, gone in ((lambda n: (10000, 9999 if n < 7 else 13000), 7), (lambda n: (10000 if n < 4 else 10025, 9999), 4), (lambda n: (10000, 9999), None),
                            (lambda n: (10000, 12003 if n < 6 else 13001), 6), (closing, 8), (ring, 8)):
            seen = self.play([''] * 12, first={'d.wait': '20:15:01'}, front=front)[0]
            there = ['d.wait' in s for s in seen]
            self.assertEqual(there, [n < (99 if gone is None else gone) for n in range(12)])

    def test_a_small_device_loads_what_draws_a_flight_only_at_its_button(self):
        """Loading Pillow takes such a device a second or two. The others do it by themselves, some seconds after the home has come."""
        line = 'https://image.tmdb.org/t/p/w1280/good.jpg\u00a6\u00a6200|אחד\u00a6\u00a6\u00a6\u00a6'
        for small, rests, begins in (('', '9600', (80, 90)), ('1', '9600', None), ('', '9590', (0, 9)), ('1', '9590', (0, 9)), ('1', '8401', (0, 9))):
            with self.subTest(small=small, button=rests), mock.patch('threading.Thread') as thread:
                at, begun = [0], []
                thread.side_effect = lambda *a, **k: begun.append((k.get('name'), at[-1])) or mock.MagicMock()
                seen, said = self.play([line] * 100, json.dumps({'good': 'L000A0B0C3-'}), first={'studio.eco': small}, button=lambda n: at.append(n) or rests)
                self.assertEqual(said, [])
                begun = [n for name, n in begun if name == 'OnyxHelper']
                self.assertEqual(len(begun), 1 if begins else 0)
                if begins:
                    self.assertTrue(begins[0] <= begun[0] <= begins[1], begun)

    def test_the_older_outlines_wait_until_the_home_stands_still(self):
        """They are drawn again in the background: not in the first seconds, never under a film, and at the worker's own pace (it was woken ten times a second)."""
        line = 'https://image.tmdb.org/t/p/w1280/good.jpg\u00a6\u00a6200|אחד\u00a6\u00a6\u00a6\u00a6'
        calls = []

        class Later:
            fine, lights, cards, tall, old, thread, calm = False, {}, {}, [], ['one'], None, False
            __init__ = want = look = card = stop = take = log = lambda *a, **k: None

            def go(self):
                calls.append(len(told))
                self.thread = object()
        for playing in (False, True):
            told, state = [], []
            calls.clear()

            class Watched(Later):
                def __setattr__(self, k, v):
                    state.append((k, v))
                    object.__setattr__(self, k, v)
            seen, said = self.play([line] * 260, json.dumps({'good': 'L000A0B0C3-'}), later=Watched, conditions=lambda c: playing and c == 'Player.HasMedia')
            self.assertEqual(said, [])
            calm = [v for k, v in state if k == 'calm']
            self.assertEqual((len(calls), calm[0], calm[-1]), (0, False, False) if playing else (1, False, True))
            if not playing:
                self.assertGreater(calm.index(True), 150, 'the first twenty seconds belong to the home')

    def test_what_another_window_waits_for_is_fetched(self):
        """"Guess the film" shows outlines of films nobody has stood on yet. It asks for them, and finds them where every other one lies."""
        far, line, wanted = 'https://image.tmdb.org/t/p/w1280/far.jpg', 'L110A0B0C3-', []

        class Later:
            fine, lights, cards, tall, old = False, {}, {}, [], []
            __init__ = look = card = stop = lambda *a, **k: None

            def want(self, p, side='', now=False, line=''):
                wanted.append((p, side, now, line))

            def take(self):
                if len(wanted) == 1:
                    wanted.append(None)
                    for n in ('far.png', 'fars.png'):
                        (self.root / n).write_bytes(b'x')
                    return far, line
        seen, said = self.play([''] * 6, json.dumps({'far': line, 'nobody': 'L000A0B0C3-'}), first={'d.ask': far + '\nhttps://image.tmdb.org/t/p/w1280/nobody.jpg\nhttps://image.tmdb.org/t/p/w1280/unknown.jpg'}, later=Later)
        self.assertEqual(wanted[0], (far, 'L', False, line))
        self.assertEqual((len(wanted), said), (2, []), 'nobody stands in the others')
        self.assertIn(far, [v for k, v in seen[-1].items() if re.fullmatch(r'd\.p\d+', k)])

    def test_the_resting_screen_waits_until_nothing_else_is_there(self):
        state = {'Window.IsActive(home)'}
        told, idle = {'inf.seen': '1'}, [95]

        def vis(condition):
            self.assertRegex(condition, r'^[\w.()! +]+$')
            return all((part.lstrip('!') in state) != part.startswith('!') for part in condition.split(' + '))
        loop = script('deep62', xbmc=types.SimpleNamespace(getCondVisibility=vis, getGlobalIdleTime=lambda: idle[0], getInfoLabel=lambda k: '', Monitor=object),
                      xbmcgui=types.SimpleNamespace(Window=lambda n: types.SimpleNamespace(getProperty=lambda k: told.get(k, ''))),
                      xbmcvfs=types.SimpleNamespace(translatePath=lambda p: p), later62=types.SimpleNamespace(Later=object, picture=None, LINE=re.compile('x')))
        self.assertTrue(loop.quiet())
        for on_top in ('System.HasActiveModalDialog', 'Player.HasMedia', 'System.ScreenSaverActive'):
            state.add(on_top)
            self.assertFalse(loop.quiet(), on_top)
            state.discard(on_top)
        for change, back in ((lambda: idle.__setitem__(0, 80), lambda: idle.__setitem__(0, 95)), (lambda: told.update({'inf.rest': '1'}), lambda: told.pop('inf.rest')),
                             (lambda: told.pop('inf.seen'), lambda: told.update({'inf.seen': '1'})), (state.clear, lambda: state.add('Window.IsActive(home)'))):
            change()
            self.assertFalse(loop.quiet())
            back()
            self.assertTrue(loop.quiet())

    def test_one_odd_film_does_not_stop_it(self):
        """An error in a script of the skin ends the script: until Kodi was started again nobody would step out of any film."""
        line = 'https://image.tmdb.org/t/p/w1280/%s.jpg\u00a62026  \u2022  דרמה\u00a6%s\u00a6\u00a6\u00a6\u00a6'
        lines = [line % ('good', '200|אחד')] * 4 + [line % ('odd', 'not a number|שני')] * 6 + [line % ('fine', '200|שלושה')] * 4
        seen, said = self.play(lines, json.dumps({'good': 'L100A0B0C3-', 'odd': 'L10112233 3-', 'fine': 'L000F0E0D5-'}))
        self.assertEqual((len(seen), len(said)), (14, 1), 'it went on, and said it once')
        self.assertEqual([(s['d.for'][-8:], s['d.side'], s['d.col']) for s in (seen[3], seen[9], seen[13])],
                         [('good.jpg', 'L', 'FF0A0B0C'), ('/odd.jpg', 'R', 'FFF6CF8B'), ('fine.jpg', 'L', 'FF0F0E0D')])

    def test_a_list_that_was_cut_off_is_as_good_as_none(self):
        """A streamer that loses its power leaves files with half of what was written, or with nothing but zeros."""
        line = 'https://image.tmdb.org/t/p/w1280/good.jpg\u00a6\u00a6200|אחד\u00a6\u00a6\u00a6\u00a6'
        for more in ('{"good": "L10', '\0' * 40, 'null', '[1, 2]', '"text"', '7', '{"good": 5, "other": null, "third": ["L"]}', '{"good": "short"}'):
            seen, said = self.play([line] * 4, json.dumps({'good': 'L000A0B0C3-'}), more)
            self.assertEqual((len(seen), said, seen[-1]['d.col']), (4, [], 'FF0A0B0C'), more)


class Sharp(unittest.TestCase):
    """A viewer of 4.0.0 wished the ones who step out were a little sharper. Two things blurred them: they moved a few pixels against the same person in the picture behind, who looked
    out beside them as a second outline, and a picture 1280 wide was drawn 1920 wide."""
    FILM, OTHER, OWN = ('https://image.tmdb.org/t/p/w1280/good.jpg', 'https://image.tmdb.org/t/p/w1280/more.jpg', 'special://skin/media/povil/deep/o_live.jpg')
    FINE = 'https://image.tmdb.org/t/p/w1920/good.jpg'

    def test_whoever_stands_in_front_moves_as_one_with_the_picture_behind(self):
        home = ET.parse(SKIN / 'xml/Home.xml').getroot()
        groups = {c.get('description'): c for c in home.iter('control') if c.get('description') in ('what passes', 'who steps out')}
        still = {name: sorted((a.get('effect'), a.get('start'), a.get('end'), a.get('center'), a.get('time'), a.get('tween'), a.get('condition')) for a in g.findall('animation') if a.get('pulse') == 'true')
                 for name, g in groups.items()}
        self.assertEqual(len(still), 2)
        self.assertGreater(len(still['what passes']), 1)
        self.assertEqual(still['what passes'], still['who steps out'])
        images = [c for c in groups['who steps out'].iter('control') if 'Property(d.q' in (c.findtext('texture') or '')]
        self.assertGreaterEqual(len(images), 3)
        for image in images:
            for a in image.findall('animation'):
                if a.get('pulse') == 'true':        # a thing of the skin's own has no second one behind it
                    self.assertIn('Property(d.for),povil/deep/o_', a.get('condition'))
            self.assertEqual(image.findtext('fadetime'), '1', 'the first picture stays until the finer one is there')

    def new(self, may=True, **told):
        window = types.SimpleNamespace(getProperty=lambda k: told.get(k, ''), setProperty=lambda k, v: told.__setitem__(k, v), clearProperty=lambda k: told.pop(k, None))
        self.may = may
        module = script('deep62', xbmc=types.SimpleNamespace(getCondVisibility=lambda c: self.may, getInfoLabel=lambda k: '', Monitor=object),
                        xbmcgui=types.SimpleNamespace(Window=lambda n: window), xbmcvfs=types.SimpleNamespace(translatePath=lambda p: 'nowhere/'), later62=types.SimpleNamespace(Later=None, picture=None, LINE=None))
        return module.Fine(), told

    def test_once_the_eye_rests_the_picture_in_front_is_as_wide_as_the_screen(self):
        fine, told = self.new(**{'d.k': '1', 'd.p1': self.FILM, 'd.q1': self.FILM, 'd.p0': self.OTHER, 'd.q0': self.OTHER})
        fine.rest(self.FILM, False)
        self.assertEqual((told['d.q1'], told['d.p1'], told['d.q0']), (self.FINE, self.FILM, self.OTHER))
        self.assertNotIn('d.fo', told)
        fine.leave(self.FILM)
        self.assertEqual(told['d.q1'], self.FINE, 'it is still the same one')
        fine.leave(self.OTHER)
        self.assertEqual(told['d.q1'], self.FILM, 'whoever comes back to it sees at once what is at hand')
        fine.rest(self.FILM, False)
        self.assertEqual(told['d.q1'], self.FINE)

    def test_a_film_nobody_steps_out_of_is_shown_so_as_a_whole(self):
        fine, told = self.new()
        fine.rest(self.FILM, True)
        self.assertEqual((told['d.f'], told['d.fo']), (self.FINE, self.FILM))
        fine.leave(self.OTHER)
        self.assertNotIn('d.fo', told)
        shown = next(c for c in ET.parse(SKIN / 'xml/Home.xml').getroot().iter('control') if 'Property(d.f)' in (c.findtext('texture') or ''))
        self.assertIn('Property(d.fo)', shown.findtext('visible'))

    def test_only_where_it_can_be_seen_and_paid_for(self):
        for what, may, eco in (('a small device', True, '1'), ('little movement, or a small window', False, '')):
            with self.subTest(what):
                fine, told = self.new(may, **{'studio.eco': eco, 'd.k': '0', 'd.p0': self.FILM, 'd.q0': self.FILM})
                fine.rest(self.FILM, False)
                fine.rest(self.FILM, True)
                self.assertEqual((told['d.q0'], told.get('d.fo')), (self.FILM, None))
                told['studio.eco'], self.may = '', True
                fine.rest(self.FILM, False)
                self.assertEqual(told['d.q0'], self.FINE, 'it is looked at again')

    def test_whoever_is_not_on_his_feet_yet_waits(self):
        fine, told = self.new(**{'d.k': '', 'd.p2': self.FILM, 'd.q2': self.FILM, 'd.p0': self.OTHER, 'd.q0': self.OTHER})
        for k in ('', '0'):             # nobody stands there, or still the one of the film before
            told['d.k'] = k
            fine.rest(self.FILM, False)
            self.assertEqual((told['d.q0'], told['d.q2']), (self.OTHER, self.FILM))
        told['d.k'] = '2'
        fine.rest(self.FILM, False)
        self.assertEqual(told['d.q2'], self.FINE)

    def test_other_pictures_stay_as_they_are(self):
        for p in (self.OWN, 'https://image.tmdb.org/t/p/original/good.jpg', 'https://example.org/w1280/good.jpg', 'special://home/w1280/good.jpg'):
            fine, told = self.new(**{'d.k': '0', 'd.p0': p, 'd.q0': p})
            fine.rest(p, False)
            self.assertEqual(told['d.q0'], p)
            fine, told = self.new()
            fine.rest(p, True)
            self.assertFalse(told.get('d.fo'), p)

    def test_what_another_run_has_left_is_put_back(self):
        fine, told = self.new(**{'d.p0': self.FILM, 'd.q0': self.FINE, 'd.fo': self.FILM, 'd.p1': self.OWN, 'd.q1': self.OWN.replace('/o_', '/f_')})
        self.assertEqual((told['d.q0'], told['d.q1'], told.get('d.fo')), (self.FILM, self.OWN.replace('/o_', '/f_'), None))

    def test_the_loop_asks_for_it_after_a_second_and_not_while_the_films_pass(self):
        line = lambda p: '%s\u00a6\u00a6200|אחד\u00a6\u00a6\u00a6\u00a6' % p
        known = json.dumps({'good': 'L000A0B0C3-', 'more': 'L000A0B0C3-'})
        play = lambda lines: Loop.play(self, lines, known, conditions=lambda c: 'Onyx2LowMotion' in c and '870092' in c)
        seen, said = play([line(self.FILM)] * 20 + [line(self.OTHER)] * 20)
        at = [n for n, s in enumerate(seen) if s.get('d.fo') == self.FILM]
        self.assertEqual(said, [])
        self.assertTrue(9 <= at[0] <= 13 and 20 <= at[-1] <= 25, at)
        self.assertEqual(seen[-1]['d.fo'], self.OTHER)
        seen, said = play([line(p) for p in (self.FILM, self.OTHER) * 8 for _ in range(6)])
        self.assertFalse([s for s in seen if s.get('d.fo')], 'somebody is walking along the row')


class SwitchOff(unittest.TestCase):
    """The menu that switches the device off opens under the finger, for a moment with "restart" in focus: whoever pressed twice in a hurry had restarted the whole computer.
    And the focus, which belongs on "exit", went one line further away each time the menu was opened."""
    RUNS, SETTLED, FIRST, MORE = ('Skin.TimerIsRunning(living_power)', 'Skin.TimerIsRunning(povil_rtl_powermenu)', 'Integer.IsEqual(Container(9000).CurrentItem,1)',
                                  'Integer.IsGreater(Container(9000).NumItems,1)')
    AT = staticmethod(lambda t: 'String.StartsWith(Skin.TimerElapsedSecs(living_power),%.1f)' % t)

    def setUp(self):
        self.root = ET.parse(SKIN / 'xml/DialogButtonMenu.xml').getroot()
        self.timers = {t.findtext('name'): t for t in ET.parse(SKIN / 'xml/Timers.xml').getroot()}

    def test_a_second_press_does_nothing(self):
        items = list(self.root.iter('item')); orders = [e for c in items for e in c.findall('onclick')]          # the line that closes the menu too: nothing at all happens
        self.assertLessEqual({'Hibernate()', 'Powerdown()', 'Reset()', 'RestartApp', 'Suspend()', 'System.LogOff', 'Minimize'}, {e.text for e in orders})
        self.assertGreater(len(orders), 2 * len(items) - 1)
        for e in orders:
            works = lambda *true: holds(e.get('condition'), set(true))
            for t in (0, .1, .2, .3, .4, .5):
                self.assertFalse(works(self.RUNS, self.AT(t), self.SETTLED, self.MORE), (e.text, t))
            self.assertTrue(works(self.RUNS, self.SETTLED, self.MORE), 'after that it works, also on the first line, for whoever has gone there')
            self.assertFalse(works(self.RUNS, self.FIRST, self.MORE), 'a slow device: the focus has not reached "exit" yet')
            self.assertTrue(works(self.RUNS, self.FIRST), 'a menu of one line')
            self.assertTrue(works(self.MORE), 'and without any clock')

    def test_exit_is_in_focus_each_time_it_opens(self):
        self.assertEqual([e.text for e in self.root.findall('onload')], ['Skin.TimerStart(living_power)', 'SetFocus(9000,99,absolute)'])
        self.assertEqual([c.get('id') for c in self.root.iter('control') if c.get('type') == 'list'], ['9000'])
        first = self.timers['povil_rtl_powermenu'].findall('onstart')          # the very first time its lines are there only a moment after it has opened
        self.assertEqual([(e.text, e.get('condition')) for e in first], [('SetFocus(9000,99,absolute)', self.FIRST)])
        self.assertIn('FORCE_CLOSE', [e.text.upper() for e in list(self.root.iter('item'))[-1].findall('onclick')][-1])

    def test_the_clock(self):
        clock = self.timers['living_power']
        self.assertEqual((clock.findtext('start'), clock.find('start').get('reset'), clock.findtext('stop')), ('Window.IsActive(shutdownmenu)', 'true', '!Window.IsActive(shutdownmenu)'))


class Start(unittest.TestCase):
    """A device on which the new look closes Kodi while it opens. Nobody there can reach the settings, so after two such starts in a row the look before it comes back by itself.
    Here is Kodi's side of it, played with the skin's own lines: behind the "who is watching" screen the skin is loaded once more (from the second time on in one run twice), and at first
    with the settings of whoever was there before. The home is opened when the skin is there for good (test_onyx_start), and only that is counted."""

    @classmethod
    def setUpClass(cls):
        def lines(name):
            return [(e.get('condition') or 'true', e.text) for e in ET.parse(SKIN / 'xml' / name).getroot().findall('onload')]
        cls.home, cls.quiet = lines('Home.xml'), lines('Custom_LivingSafe.xml')
        cls.clocks = {t.findtext('name'): t for t in ET.parse(SKIN / 'xml/Timers.xml').getroot()}

    def fresh(self, profiles=1, login=False):
        self.profiles, self.login, self.disk, self.props, self.writes = profiles, login, '', {}, 0

    def starts(self, window):
        self.kodi, self.scripts = Kodi('TopOwn_movie', profiles=self.profiles, window=window, LivingStarts=self.disk), 0
        self.kodi.home = self.props
        return self.kodi

    def does(self, lines):
        """What the window that has just been opened does. Returns where Kodi goes from here."""
        self.kodi.done = []
        self.kodi.do([(c if c != 'true' else None, w) for c, w in lines if re.search(r'LivingStarts|living[.](count|safe)|ReplaceWindow|look60[.]py,safe', w)])
        return self.went()

    def went(self):
        ways = [a[len('ReplaceWindow('):-1] for a in self.kodi.done if a.startswith('ReplaceWindow(')]
        self.assertLess(len(ways), 2, 'one way out')
        self.writes += len([a for a in self.kodi.done if a.startswith('Skin.SetString(LivingStarts,')])
        self.scripts += self.kodi.done.count('RunScript(special://skin/scripts/look60.py,safe)')
        return {'10000': 'home'}.get(ways[0], ways[0]) if ways else None

    def begin(self, slow=False, same_run=False):
        """One start of Kodi, up to the moment its window stands. slow: what is written to the settings is on the disk before the skin is loaded again."""
        if not same_run:
            self.props = {}
        kodi, windows = self.starts('loginscreen' if self.login else 'splash'), []
        for again in range((3 if same_run else 2) if self.login else 1):
            if again and not slow:
                kodi.strings['LivingStarts'] = self.disk
            kodi.startup()
            windows.append(self.went())
        self.assertEqual(windows[:-1], [None] * (len(windows) - 1), 'nothing is opened that the next loading of the skin would throw away')
        self.assertIn(windows[-1], ('home', '1175'), 'there is always a window to go to')
        self.does(self.quiet if windows[-1] == '1175' else self.home)
        self.disk = kodi.strings.get('LivingStarts', '')
        return windows[-1]

    def test_the_third_start_is_a_quiet_one(self):
        for login, slow in ((False, False), (True, False), (True, True)):
            with self.subTest(login=login, slow=slow):
                self.fresh(login=login)
                self.assertEqual([(self.begin(slow), self.disk) for _ in range(3)], [('home', '1'), ('home', '2'), ('1175', '2')])
                self.assertEqual(self.scripts, 1, 'and there the look is changed, once')
                self.assertEqual(self.props['living.safe'], 'go')

    def test_with_several_profiles_nothing_is_ever_written(self):          # at that moment Kodi may hold the settings of another one
        for login in (False, True):
            for disk in ('', '1', '2'):
                self.fresh(3, login)
                self.disk = disk
                self.assertEqual([self.begin() for _ in range(4)], ['home'] * 4)
                self.assertEqual((self.writes, self.disk, self.props.get('living.count')), (0, disk, None))

    def test_whoever_logs_in_again_and_again_starts_kodi_only_once(self):
        self.fresh(login=True)
        self.assertEqual([self.begin(same_run=k > 0) for k in range(5)], ['home'] * 5)
        self.assertEqual(self.disk, '1')
        self.assertEqual([self.begin(), self.begin(same_run=True), self.disk], ['home', 'home', '2'])

    def test_an_odd_count_opens_a_home(self):
        for odd in ('3', 'true', '02'):
            self.fresh()
            self.disk = odd
            self.assertEqual((self.begin(), self.disk), ('home', odd))

    def test_the_quiet_window(self):
        root = ET.parse(SKIN / 'xml/Custom_LivingSafe.xml').getroot()
        self.assertEqual(root.get('id'), '1175')
        self.assertEqual([f.name for f in (SKIN / 'xml').glob('*.xml') if ET.parse(f).getroot().get('id') == '1175'], ['Custom_LivingSafe.xml'])
        self.fresh()
        self.props = {'living.safe': 'done'}
        self.starts('startup')
        self.assertEqual((self.does(self.quiet), self.scripts), ('home', 0), 'the look has been changed, and the skin was loaded again')
        self.assertEqual({c.get('type') for c in root.iter('control')}, {'label'}, 'nothing here that a weak device could fall over')

    def test_a_start_that_went_well_is_forgotten(self):
        clock = self.clocks['living_start']
        self.assertEqual([(e.text, e.get('condition')) for e in clock.findall('onstop')], [(w, '!Window.IsActive(loginscreen)') for w in ('Skin.Reset(LivingStarts)', 'ClearProperty(living.count,home)')],
                         'never while one profile is changed for another')
        begins = lambda count, *true: holds(clock.findtext('start'), {'String.IsEqual(Window(home).Property(living.count),%s)' % count} | set(true))
        for count in '12':
            self.assertTrue(begins(count, 'Window.IsActive(home)'))
            self.assertTrue(begins(count), 'also for those whose Kodi opens another window than the home')
            for before in ('startup', 'loginscreen', '1175'):
                self.assertFalse(begins(count, 'Window.IsActive(%s)' % before), before)
        self.assertFalse(begins('', 'Window.IsActive(home)'))
        ends = lambda *true: holds(clock.findtext('stop'), set(true))
        five, twelve = ('Integer.IsGreaterOrEqual(Skin.TimerElapsedSecs(living_start),%d)' % n for n in (5, 12))
        self.assertFalse(ends('Window.IsActive(home)'), 'a key that was pressed before the home stood says nothing about it')
        self.assertFalse(ends('Window.IsActive(home)', five, 'System.IdleTime(3)'))
        self.assertTrue(ends('Window.IsActive(home)', five), 'somebody uses the home')
        self.assertTrue(ends('Window.IsActive(home)', five, twelve, 'System.IdleTime(3)'))
        self.assertTrue(ends('System.IdleTime(3)'), 'the home was left for another window')

    def test_nobody_stays_in_the_quiet_window(self):
        back = self.clocks['living_back']
        self.assertEqual([(e.text, e.get('condition')) for e in back.findall('onstop')], [(w, 'Window.IsActive(1175)') for w in ('SetProperty(living.count,2,home)', 'ReplaceWindow(home)')],
                         'and that home is waited for like any other: when it stands, the count is forgotten')
        self.assertTrue(holds(back.findtext('stop'), {'Window.IsActive(1175)', 'Integer.IsGreaterOrEqual(Skin.TimerElapsedSecs(living_back),40)'}))

    def test_the_older_looks_count_nothing(self):
        with zipfile.ZipFile(SKIN / 'looks/onyx3.zip') as pack:
            for name in ('Startup.xml', 'Home.xml', 'Timers.xml'):
                self.assertNotIn(b'LivingStarts', pack.read('xml/' + name))


class Press(unittest.TestCase):
    """One press opens one window. A small device needs a few seconds until the window of a script is there; whoever pressed again meanwhile had two of them,
    one on top of the other, and the second took away the pictures of the first (scripts/wait62.py)."""
    FREE = 'String.IsEmpty(Window(home).Property(d.wait))'
    SCRIPT = re.compile(r'RunScript\(special://skin/scripts/(?:(?:inf62|onyx21|living60)\.py,(.+)|look60\.py,(ask))\)$')

    def presses(self):
        for name, tag in (('Home.xml', 'onclick'), ('DialogVideoInfo.xml', 'onclick'), ('Includes_POVIL_Home.xml', 'onup')):
            for c in ET.parse(SKIN / 'xml' / name).getroot().iter():
                for e in c.findall(tag):
                    found = self.SCRIPT.match(e.text or '')
                    if found and (tag != 'onup' or 'cinema51' in e.text):
                        yield name, found[1] or found[2], e.get('condition') or '', c.findall(tag)

    def test_nothing_is_started_while_another_one_is_on_its_way(self):
        seen = {}
        for name, what, condition, does in self.presses():
            seen.setdefault(name, []).append(what)
            self.assertTrue(holds(condition, {self.FREE, 'Control.IsVisible(871035)'} if what == 'discover' else {self.FREE}), (name, what))          # ("by mood" is one of the questions of the search)
            self.assertFalse(holds(condition, set()), (name, what))
            mine = [e.text for e in does if e.get('condition') == condition]
            said = 'SetProperty(d.wait,$INFO[System.Time(hh:mm:ss)] %s,home)' % what.replace(',', '.')
            self.assertEqual((mine[0][:10], mine[1:]), ('RunScript(', [said]), (name, what))
        self.assertEqual((len(seen['DialogVideoInfo.xml']), len(seen['Includes_POVIL_Home.xml'])), (7, 2))
        self.assertGreater(len(seen['Home.xml']), 30)
        self.assertLessEqual({'dive,movie', 'dive,tvshow', 'duel,movie', 'guess', 'puzzle', 'mosaic', 'tonight,movie', 'tonight,tvshow', 'board43', 'ask'}, set(seen['Home.xml']))

    def test_whatever_becomes_of_the_script_the_button_works_again(self):
        timer = next(t for t in ET.parse(SKIN / 'xml/Timers.xml').getroot() if t.findtext('name') == 'living_press')
        late = 'Integer.IsGreaterOrEqual(Skin.TimerElapsedSecs(living_press),12)'
        self.assertEqual((timer.findtext('start'), timer.find('start').get('reset'), timer.findtext('onstop')), ('!' + self.FREE, 'true', 'ClearProperty(d.wait,home)'))
        for told, over in ((set(), False), ({late}, True), ({self.FREE}, True)):
            self.assertEqual(holds(timer.findtext('stop'), told), over)

    def test_whoever_waits_is_told_so(self):
        for name, below, here in (('Home.xml', 'living row name', {'Control.IsVisible(870096)'}), ('DialogVideoInfo.xml', 'inf hint', {'Window.IsTopmost(movieinformation)'})):
            groups = {c.get('description'): c for c in ET.parse(SKIN / 'xml' / name).getroot().iter('control') if c.get('description')}
            sign = groups['it is coming']
            self.assertTrue(holds(sign.findtext('visible'), here), name)
            self.assertFalse(holds(sign.findtext('visible'), here | {self.FREE}), name)
            self.assertFalse(holds(sign.findtext('visible'), set()), 'something else stands there: ' + name)
            comes = next(a for a in sign.findall('animation') if a.get('type') == 'Visible').find('effect')
            self.assertGreaterEqual(int(comes.get('delay')), 600, 'a quick device has the window there before that')
            gives_way = groups[below].find('animation')
            self.assertEqual((gives_way.get('condition'), gives_way.find('effect').get('end')), ('!' + self.FREE, '0'), 'they stand in the same place')

    def wait(self, told, *argv, **more):
        window = types.SimpleNamespace(getProperty=lambda k: told.get(k, ''), clearProperty=lambda k: told.pop(k, None))
        with mock.patch.object(sys, 'argv', ['special://skin/scripts/x.py', *argv]):
            return script('wait62', xbmcgui=types.SimpleNamespace(Window=lambda n: window, **more))

    def test_a_script_ends_only_its_own_wait(self):
        told = {'d.wait': '20:15:01 dive.movie'}
        mine, page = self.wait(told, 'dive', 'movie'), self.wait(told, 'match')         # (the page of a film starts one by itself when it opens)
        page.over()
        self.assertEqual(told, {'d.wait': '20:15:01 dive.movie'})
        mine.over()
        self.assertEqual(told, {})
        told['d.wait'] = '20:15:04 dive.movie'          # the next press, while the first script is still tidying up
        mine.over()
        self.assertEqual(told, {'d.wait': '20:15:04 dive.movie'})
        for name in ('inf62', 'onyx21', 'living60'):
            self.assertRegex(text(SKIN / 'scripts' / (name + '.py')), r"\nif __name__ ?== ?'__main__':(?:.|\n)*\n +finally:\s*(?:u\.)?wait62\.over\(\)\s*$")


    def test_what_counts_as_the_window(self):
        HOME, PAGE, NEW, RING = (10000, 9999), (10000, 12003), (10000, 13000), (10000, 10138)
        for name, front, gone in (('the ordinary way', [HOME] * 4 + [NEW], 4), ('nothing comes', [HOME] * 99, None), ('another place', [HOME] * 3 + [(10025, 9999)], 3),
                                  ('from the page of a film', [PAGE] * 30 + [NEW], 30), ('a ring over the page', [PAGE] * 2 + [RING] * 2 + [PAGE] * 30 + [NEW], 34),
                                  ('first of all a ring', [RING] * 2 + [HOME] * 5 + [NEW], 7), ('first of all a ring over the page', [RING] * 2 + [PAGE] * 5 + [NEW], 7),
                                  ('the page is closed meanwhile', [PAGE] * 3 + [HOME] * 20 + [NEW], 23),
                                  ('one is still closing', [NEW] * 5 + [HOME] * 20 + [NEW], 25), ('the loop came too late to see it come', [NEW] * 99, 10)):
            told, now, at = {'d.wait': '20:15:01 dive.movie'}, [50.0], [0]
            w = self.wait(told, getCurrentWindowId=lambda: front[at[0]][0], getCurrentWindowDialogId=lambda: front[at[0]][1])
            before, seen = ('', None, 0), None
            with mock.patch.object(w, 'time', types.SimpleNamespace(monotonic=lambda: now[0])):
                for at[0] in range(len(front)):
                    before = w.arrived(told.get('d.wait', ''), before)
                    now[0] += .101
                    if not told:
                        seen = at[0]
                        break
            self.assertEqual(seen, gone, name)


class OverATrailer(unittest.TestCase):
    """While a video plays Kodi's own home takes Back for itself: it opens the full-screen player over the trailer, and no button of the skin
    hears the key. What the key does then stands in the clock that brings the home back."""
    NO_MAP, MAP = 'String.IsEmpty(Window(home).Property(inf.all))', '!String.IsEmpty(Window(home).Property(inf.all))'

    @classmethod
    def setUpClass(cls):
        cls.clocks = {c.findtext('name'): c for c in ET.parse(SKIN / 'xml/Timers.xml').getroot().findall('timer')}

    def test_no_trailer_plays_behind_the_map_of_places(self):
        start, stop = self.clocks['povil_trailer'].findtext('start'), self.clocks['povil_trailer_stop'].findtext('start')
        self.assertIn(' + %s + ' % self.NO_MAP, start, 'Back would do nothing on the map until the trailer has ended')
        outside, inside = stop.split('[', 1)
        self.assertNotIn('inf.all', outside)
        self.assertRegex(inside, re.escape(' | ' + self.MAP) + r'[ \]]', 'one that was on its way comes after the map has opened')

    def test_back_opens_the_map_over_a_trailer_as_it_does_without_one(self):
        home, back = ET.parse(SKIN / 'xml/Home.xml').getroot(), self.clocks['povil_trailer_a_back'].findall('onstart')
        self.assertEqual(back[0].text, 'Action(FullScreen)', 'the home comes back first')
        at_the_top = [n for n in back if ' + Skin.TimerIsRunning(living_head) + ' in (n.get('condition') or '')]
        # (5.0.1: from the buttons Back leads to the tab first, as it does from a row)
        chips = next(c for c in home.iter('control') if c.get('id') == '9100' and c.get('type') == 'grouplist')
        self.assertEqual([(n.get('condition'), n.text) for n in chips.findall('onback')], [('!Player.HasMedia', 'SetFocus($VAR[F5tab])')])
        for group in ('9000',):
            own = [n for c in home.iter('control') if c.get('id') == group and c.get('type') == 'grouplist' for n in c.findall('onback')]
            self.assertEqual([n.text for n in own], [n.text for n in at_the_top], group)
            for ours, theirs in zip(own, at_the_top):
                self.assertTrue(set(ours.get('condition').split(' + ')) - {'!Player.HasMedia'} <= set(theirs.get('condition').split(' + ')), group)
        for n in at_the_top:
            self.assertIn('!Skin.TimerIsRunning(povil_trailer_alone)', n.get('condition'), 'over a trailer that has the screen to itself Back brings the words back')
            self.assertIn(' + ' + self.NO_MAP + ' + ', n.get('condition'))

    def test_back_closes_the_map_while_the_trailer_is_still_on_its_way_out(self):
        keys = [c for c in ET.parse(SKIN / 'xml/Home.xml').getroot().iter('control') if c.get('type') == 'button' and re.fullmatch('53..', c.get('id') or '') and c.findall('onback')]
        self.assertGreater(len(keys), 8)
        there = [n.text for n in self.clocks['povil_trailer_a_back'].findall('onstart') if n.get('condition') == 'Window.Previous(home) + ' + self.MAP]
        for key in keys:
            self.assertEqual([n.text for n in key.findall('onback')], there, key.get('id'))
        late = self.clocks['living_map_back']                            # the trailer has let go of its name already, and povil_trailer_a_back does not start
        self.assertEqual((late.findtext('start'), late.findtext('stop')), ('Window.IsActive(fullscreenvideo) + ' + self.MAP, 'Window.IsActive(home)'))
        self.assertEqual([(n.get('condition'), n.text) for n in late.findall('onstop')], [(self.MAP, a) for a in there])
        self.assertEqual(late.findall('onstart'), [], 'it may be a film that was started from a phone: that one stays on the screen')

    def test_back_rises_from_a_row_over_a_trailer(self):
        up = [n.get('condition').split(' + ') for n in self.clocks['povil_trailer_a_back'].findall('onstart') if n.text == 'SetFocus($VAR[F5tab])']
        self.assertEqual(len(up), 1)
        self.assertTrue({'Window.Previous(home)', '!Skin.TimerIsRunning(povil_trailer_alone)', '!Skin.TimerIsRunning(living_head)', self.NO_MAP} <= set(up[0]))

    def test_where_the_focus_was_is_known_while_the_player_covers_the_home(self):
        clock = self.clocks['living_head']
        start, stop = clock.findtext('start'), clock.findtext('stop')
        for group in ('9000',):                           # (5.0.1: the buttons are no longer the head of the page)
            self.assertIn('ControlGroup(%s).HasFocus()' % group, start)
            self.assertIn('!ControlGroup(%s).HasFocus()' % group, stop)
        self.assertTrue(stop.startswith('Window.IsActive(home) + '), 'it would stop the moment the player opens, and Back would not know where it was')


class Words(unittest.TestCase):
    """What deep62.py makes of a text so that it fits beside whoever stands in the picture."""
    @classmethod
    def setUpClass(cls):
        cls.d = script('deep62', xbmc=types.SimpleNamespace(getInfoLabel=lambda n: '', Monitor=object),
                       xbmcgui=types.SimpleNamespace(Window=lambda n: mock.MagicMock()),
                       xbmcvfs=types.SimpleNamespace(translatePath=lambda p: str(SKIN) + '/' + p.split('//', 1)[1].split('/', 1)[1]),
                       later62=types.SimpleNamespace(Later=object, picture=None, LINE=re.compile('.')))

    def test_the_letters_it_measures_are_the_skin_s_own(self):
        self.assertGreater(len(self.d.WIDE), 120)
        self.assertTrue(set('אבגדהוזחטיכלמנסעפצקרשתםןץףךabcxyzABCXYZ0123456789 -:') <= set(self.d.WIDE))

    def test_a_long_name_is_written_smaller_and_never_cut(self):
        sizes = [int(self.d.large('200|' + name)) for name in ('דיונה', 'שובר שורות והדרך חזרה הביתה', 'המסע הארוך מאוד אל הקצה האחרון של העולם הגדול שמעבר להרים')]
        self.assertEqual(sizes, sorted(sizes))
        self.assertEqual((sizes[0], self.d.large('200|')), (1, '1'))
        self.assertEqual(self.d.large('90|' + 'מילה ' * 40), '4', 'the smallest there is')

    def test_a_name_that_is_let_into_its_box_is_drawn_whole(self):
        """Kodi counts whole lines: one hair of a line too many, and it is counted as one less, drawn too low and cut in the middle. A line is the whole cell
        of the letters (1.47 times their size), and at 720 lines it is rounded up to a whole dot."""
        cell, more = 1.0478515625 + .4208984375, 10                      # (hhea of OnyxUI-Bold.ttf; what the box has over the height the loop is told)
        fonts = {f.findtext('name'): int(f.findtext('size')) for f in ET.parse(SKIN / 'xml/Font.xml').getroot().find('fontset').findall('font')}
        sizes, seen = {'lv_hero': 1, 'lv_h1': 2, 'dp_n3': 3, 'dp_n4': 4}, 0
        self.assertEqual([fonts[n] for n in sizes], list(self.d.SIZES))
        for path in ours():
            if path.suffix != '.xml' or 'Property(d.n)' not in text(path):
                continue
            for box in ET.parse(path).getroot().iter('control'):
                if box.get('type') != 'textbox' or box.findtext('aligny') != 'center' or box.findtext('font') not in sizes:
                    continue
                if 'Property(d.n)' not in ''.join(v.text or '' for v in box.findall('visible')):
                    continue
                px, high = fonts[box.findtext('font')], number(box, 'height')
                told = max(map(int, re.findall(r'<label>[^\u00a6<]*\u00a6[^\u00a6<]*\u00a6(\d+)\|', text(path))), default=high - more)      # the height the window tells the loop
                let_in, seen = int((min(told, high) + 4) // (px * 1.47)), seen + 1
                for screen in (1, 2 / 3, 2):
                    line = math.ceil(cell * px * screen - 1e-6) / screen
                    self.assertGreaterEqual(int(high / line), let_in, '%s: %s in a box of %d' % (path.name, box.findtext('font'), high))
        self.assertGreater(seen, 40)

    def test_no_line_in_the_middle_of_a_box_is_taller_than_the_box(self):
        fonts = {f.findtext('name'): float(f.findtext('size')) for f in ET.parse(SKIN / 'xml/Font.xml').getroot().find('fontset').findall('font')}
        for path in ours():
            if path.suffix != '.xml' or '<aligny>center</aligny>' not in text(path):
                continue
            for box in ET.parse(path).getroot().iter('control'):
                if box.get('type') == 'textbox' and box.findtext('aligny') == 'center' and box.findtext('font') in fonts and (box.findtext('height') or '').isdigit():
                    if 'Property(d.n)' not in ''.join(v.text or '' for v in box.findall('visible')):
                        self.assertGreater(number(box, 'height'), 1.469 * fonts[box.findtext('font')], (path.name, box.findtext('label')))

    def test_the_line_of_details_loses_its_last_genres_first(self):
        line = '2024  \u2022  דרמה / מתח / מדע בדיוני / הרפתקאות  \u2022  2:46 שעות  \u2022  16+'
        self.assertEqual(self.d.fits(line, 5000), line)
        self.assertEqual(self.d.fits(line, 560), '2024  \u2022  דרמה / מתח  \u2022  2:46 שעות  \u2022  16+')
        self.assertEqual(self.d.fits(line, 10), '2024  \u2022  דרמה  \u2022  2:46 שעות  \u2022  16+', 'year, length and age always stay')
        self.assertEqual(self.d.room('603|abc', 'R0'), ('abc', 603))
        self.assertEqual([self.d.room('abc', 'R%d1' % n)[1] for n in (0, 1, 2)], [740, 640, 560])

    def test_an_episode_is_named_once(self):
        for told, shown in (('עונה 2, פרק 3  \u00b7  2024-05-01 Show S02E03 - The Letter', 'עונה 2, פרק 3  \u00b7  The Letter'),
                            ('עונה 2, פרק 3  \u00b7  פרק 3', 'עונה 2, פרק 3'),
                            ('עונה 1, פרק 1  \u00b7  [COLOR red]הפיילוט[/COLOR]', 'עונה 1, פרק 1  \u00b7  הפיילוט'),
                            ('עונה 1, פרק 1', 'עונה 1, פרק 1'), ('', '')):
            self.assertEqual(self.d.episode(told, 900), shown)
        cut = self.d.episode('עונה 1, פרק 1  \u00b7  ' + 'מילה ארוכה ' * 12, 500)
        self.assertTrue(cut.endswith('\u2026') and self.d.long(cut[:-1], 29) <= 500)

    def test_an_episode_that_waits_is_called_by_its_series(self):
        """"What do we go on with tonight": some add-ons write the date, the series and the number into an episode's own name."""
        code = text(SKIN / 'scripts/onyx21.py')
        kept = {'re': re}
        exec(code[code.index('def bare62('):code.index('def catalog(')], kept)
        for name, series, said in (('[04-25-2011] משחקי הכס: 1x02 - דרך המלך', 'משחקי הכס', 'דרך המלך'),
                                   ('04-25-2011 משחקי הכס: 1x02 - דרך המלך', 'משחקי הכס', 'דרך המלך'),
                                   ('דרך המלך', 'משחקי הכס', 'דרך המלך'), ('פרק 2', '', 'פרק 2'), ('24', '24', '24')):
            self.assertEqual(kept['bare62'](name, series), said)
        for asked in ("setv('headline',current.get('series')or", "it.get('series')or it.get('title','')"):
            self.assertIn(asked, code)

    def test_what_a_search_for_sources_says_is_counted(self):
        self.assertEqual(self.d.counted('4K: 3 | 1080p: 12 | 720p: 1 | SD: 0[CR]4K: 1 | 1080p: 2[CR]Remaining: Alpha, Beta')[:2], ([4, 14, 1], 19))
        self.assertIn('2', self.d.counted('4K: 3 | SD: 0[CR]Remaining: Alpha, Beta')[2])
        self.assertIsNone(self.d.counted('Loading...'))

    def test_the_light_of_a_small_window_is_one_colour(self):
        """The line of a film also says where the camera goes; a colour is eight letters and nothing after them."""
        lines = {'abc': 'R01A1B2C30-'}
        for plain, colour in ((False, 'FFA1B2C3'), (True, 'FFF6CF8B')):
            m = script('inf62', xbmc=types.SimpleNamespace(getCondVisibility=lambda q: plain, Monitor=object), xbmcgui=mock.MagicMock(),
                       xbmcvfs=types.SimpleNamespace(translatePath=lambda p: p), living60=mock.MagicMock(),
                       deep62=types.SimpleNamespace(known=lambda: lines, stem=lambda u: u, GOLD='FFF6CF8B'))
            self.assertEqual(m.light('abc'), colour)
            self.assertEqual(m.light('nobody has cut it'), 'FFF6CF8B')

    def test_a_picture_is_known_by_its_name_however_it_is_written(self):
        for p in ('https://image.tmdb.org/t/p/w1280/abc.jpg', 'image://https%3a%2f%2fimage.tmdb.org%2ft%2fp%2fw780%2fabc.jpg/', 'povil/x/abc.png'):
            self.assertEqual(self.d.stem(p), 'abc')


class Pictures(unittest.TestCase):
    """inf62.py: the guessing game, and the time behind whoever a film is about."""
    PICTURE = 'https://image.tmdb.org/t/p/w1280'

    def setUp(self):
        import tempfile
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.films, self.root = Path(folder.name) / 'films', Path(folder.name) / 'root'
        self.films.mkdir()
        self.root.mkdir()
        self.told, self.notes, self.labels, self.counts = {}, [], {}, {}
        core = types.SimpleNamespace(p=lambda k: self.told.get(k, ''), store=Path(folder.name), note=self.notes.append, count=lambda n: self.counts.get(n, 0),
                                     clean=lambda t: t, allowed=lambda: True, mon=types.SimpleNamespace(waitForAbort=lambda n: False))
        self.stage = types.SimpleNamespace(SHELF='', FILMS=str(self.films), ROOT=str(self.root), GOLD='FFF6CF8B', known=dict,
                                           stem=lambda p: p.rsplit('/', 1)[-1].split('.')[0],
                                           where=lambda s: next((str(d) for d in (self.root, self.films) if (d / (s + '.png')).exists()), None))
        window = types.SimpleNamespace(getProperty=lambda k: self.told.get(k, ''), setProperty=self.told.__setitem__, clearProperty=lambda k: self.told.pop(k, None))
        self.sut = script('inf62', xbmc=types.SimpleNamespace(sleep=lambda n: None, getCondVisibility=lambda c: False), xbmcvfs=mock.MagicMock(), deep62=self.stage,
                          xbmcgui=types.SimpleNamespace(Window=lambda n: window, WindowXMLDialog=object, WindowXML=object),
                          living60=types.SimpleNamespace(u=core, get=lambda k: self.labels.get(k, ''), vis=lambda c: False, Verdict=object))

    def test_without_a_connection_everybody_still_guesses_the_same_three(self):
        films = [(i, 'סרט %d' % i, 2000 + i, '/film%02d.jpg' % i, []) for i in range(30)]
        for i in range(8, 20):
            (self.films / ('film%02d.png' % i)).write_bytes(b'x')
        with mock.patch.object(self.sut, 'table', lambda: films), mock.patch.object(self.sut, 'soon', lambda p: self.fail('there is no shelf to wait for')):
            self.assertEqual(self.sut.there(films[9:12], 5), films[9:12], 'all three are here')
            got = [self.sut.there(films[6:9], day) for day in (5, 5, 6)]
            (self.root / 'film01.png').write_bytes(b'x')          # what this device gathered itself makes no difference
            self.assertEqual(self.sut.there(films[6:9], 5), got[0])
            self.assertEqual(got[0], got[1])
            self.assertNotEqual(got[0], got[2], 'others the next day')
            for three in got + [self.sut.there(films[6:9])]:
                self.assertEqual(len({f[0] for f in three}), 3)
                self.assertTrue(all((self.films / f[3][1:].replace('jpg', 'png')).exists() for f in three))
            for f in list(self.films.iterdir())[2:]:
                f.unlink()
            self.assertEqual(self.sut.there(films[6:9], 5), [], 'and with nothing here the game says so')

    def test_the_time_stands_behind_somebody_who_is_here(self):
        (self.films / 'clock.json').write_text(json.dumps({'here': 'L1200', 'far': 'R2210', 'own': 'M20'}))
        for folder, name in ((self.films, 'here'), (self.root, 'own')):
            (folder / (name + '.png')).write_bytes(b'x')
        self.counts[5011] = 4
        for i, name in enumerate(('here', 'far', 'own', 'unknown')):
            at = 'Container(5011).ListItemAbsolute(%d).' % i
            self.labels.update({at + 'Art(fanart)': '%s/%s.jpg' % (self.PICTURE, name), at + 'Title': name})
        clocks = lambda: {d['title']: d['clk'] for d in self.sut.resting()}
        self.assertEqual(clocks(), {'here': 'L1200', 'far': '', 'own': 'M20', 'unknown': ''})
        self.stage.SHELF = 'https://example.com'
        self.assertEqual(clocks(), {'here': 'L1200', 'far': 'R2210', 'own': 'M20'}, 'it can be fetched; and with three of them the others are left out')

    def test_the_resting_screen_comes_once(self):
        self.told['inf.rest'] = '1'
        with mock.patch.object(self.sut, 'resting', lambda only: self.fail('one is there already')):
            self.sut.rest()


class More(unittest.TestCase):
    """inf61.py: one film opens out of another. While the next one is looked for the page steps aside (inf.go)."""
    def test_when_there_is_nothing_to_open_the_page_comes_back(self):
        labels = {'ListItem.DBType': 'movie', 'ListItem.UniqueID(tmdb)': '603', 'Container(5201).ListItem.UniqueID(tmdb)': '604', 'Container(5201).ListItem.FolderPath': 'plugin://x'}
        for how in ('no network', 'nothing'):
            told, during, notes = {}, [], []

            def directory(*a):
                during.append(dict(told))
                if how == 'no network':
                    raise OSError
                return []
            window = types.SimpleNamespace(getProperty=lambda k: told.get(k, ''), setProperty=told.__setitem__, clearProperty=lambda k: told.pop(k, None))
            script('inf61', xbmc=types.SimpleNamespace(getInfoLabel=lambda k: labels.get(k, ''), getCondVisibility=lambda c: False, log=lambda *a: None, LOGWARNING=2, sleep=lambda n: None),
                   xbmcgui=types.SimpleNamespace(Window=lambda n: window, Dialog=lambda: types.SimpleNamespace(notification=lambda *a, **k: notes.append(a[1]))),
                   xbmcvfs=types.SimpleNamespace(translatePath=lambda n: n), povil_ranked=types.SimpleNamespace(POV='plugin://plugin.video.pov/?', directory=directory))
            self.assertEqual((during, told, notes), ([{'inf.go': '1'}], {}, ['משהו לא הסתדר, נסו שוב עוד רגע']), how)


class Wall(unittest.TestCase):
    """Back from the menu: every place of the build on one wall, in the order of the viewer's own menu and without a gap."""
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('onyx_wall62', SKIN / 'scripts/wall62.py')
        cls.wall = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.wall)
        cls.home = ET.parse(SKIN / 'xml/Home.xml').getroot()

    def menu(self, strings=(), flags=()):
        strings = dict(strings)
        return self.wall.menu(lambda q: strings.get(q[len('Skin.String('):-1], ''), lambda q: q[len('Skin.HasSetting('):-1] in flags)

    def test_a_row_that_is_not_full_stands_in_the_middle(self):
        self.assertEqual(self.wall.seats(9), ['1a', '1c', '1e', '2a', '2c', '2e', '3a', '3c', '3e'])
        self.assertEqual(self.wall.seats(8)[6:], ['3b', '3d'])
        self.assertEqual(self.wall.seats(7)[6:], ['3c'])
        self.assertEqual(self.wall.seats(6), ['4a', '4c', '4e', '5a', '5c', '5e'])
        self.assertEqual(self.wall.seats(2), ['2b', '2d'])
        self.assertEqual(self.wall.seats(10)[7:], ['7i', '8g', '8h'])
        self.assertEqual(self.wall.seats(11)[:4] + self.wall.seats(11)[8:], ['6f', '6g', '6h', '6i', '8j', '8l', '8k'])
        for n in range(1, 12):
            self.assertEqual(len(set(self.wall.seats(n))), n, n)

    def test_it_follows_the_viewer_s_menu(self):
        self.assertEqual(self.menu(), list(self.wall.BAR))
        self.assertEqual(self.menu(flags=('POVILHideTab_kids', 'POVILHideTab_movies', 'POVILHideTab_settings')),
                         [t for t in self.wall.BAR if t != 'kids'], 'the films and the settings are always on the menu')
        order = ['settings', 'own1', 'tv', 'own2', 'movies', 'tv', 'gone', 'search']
        strings = {'POVILBar_%d' % p: t for p, t in enumerate(order)}
        strings['POVILTabOwn_1_cmd'] = 'ActivateWindow(Weather)'
        self.assertEqual(self.menu(strings), list(self.wall.BAR), 'an order that is not in use')
        self.assertEqual(self.menu(strings, ('POVILBarOrdered', 'POVILHideTab_search')), ['settings', 'own1', 'tv', 'movies'],
                         'each once, and an own button only when it does something')
        everything = {'POVILBar_%d' % p: t for p, t in enumerate(self.wall.MINE + self.wall.BAR)}
        everything.update(POVILTabOwn_1_cmd='ActivateWindow(Weather)', POVILTabOwn_2_path='plugin://x/')
        self.assertEqual(self.menu(everything, ('POVILBarOrdered',)), list(self.wall.MINE + self.wall.BAR), 'nobody\'s place is left off the wall')

    def test_what_is_told_is_what_the_window_asks(self):
        told = self.wall.told(['movies', 'own1', 'settings', 'tv'])
        self.assertEqual((told['inf.at.own1'], told['inf.key.own1'], told['inf.at.kids'], told['inf.key.kids'], told['inf.lines']),
                         ('4c', '5302', '', '', '2'))
        self.assertEqual([told['inf.cell.%d' % k] for k in range(11)], ['4a', '4c', '4e', '5c'] + [''] * 7)
        self.assertEqual((told['inf.many'], self.wall.told(self.wall.BAR + self.wall.MINE)['inf.many']), ('', '1'))
        home = text(SKIN / 'xml/Home.xml') + text(SKIN / 'xml/Includes_POVIL_Home.xml')
        asked = set(re.findall(r'Window\(home\)\.Property\((inf\.(?:at\.\w+|key\.\w+|cell\.\d+|lines|many))\)', home))
        self.assertEqual(asked, set(told))

    def test_no_key_leads_to_a_cell_that_is_not_there(self):
        """Every cell, with every number of places: each key ends on a cell that exists, and every cell can be reached."""
        cells = {int(c.get('id')) - self.wall.FIRST: c for c in self.home.iter('control')
                 if c.get('type') == 'button' and (c.get('id') or '').isdigit() and self.wall.FIRST <= int(c.get('id')) < self.wall.FIRST + 11}
        self.assertEqual(sorted(cells), list(range(11)))
        for n in range(1, 12):
            def goes(k, way):
                for a in cells[k].findall(way):
                    there = re.findall(r'inf\.cell\.(\d+)', a.get('condition') or '')
                    if all(int(c) < n for c in there) and (n > 9 or 'inf.many' not in (a.get('condition') or '')):
                        return int(a.text) - self.wall.FIRST
            seen, new = {0}, [0]
            while new:
                k = new.pop()
                for way in ('onleft', 'onright', 'onup', 'ondown'):
                    to = goes(k, way)
                    self.assertTrue(0 <= to < n, (n, k, way, to))
                    if to not in seen:
                        seen.add(to)
                        new.append(to)
            self.assertEqual(seen, set(range(n)))


class Welcome(unittest.TestCase):
    """The real functions of hello62.py, with a clock that jumps a quarter of a second at a time."""
    START, MODAL, VIDEO, TITLE = 'Window.IsActive(home)', 'System.HasActiveModalDialog', 'Player.HasVideo', '!String.IsEmpty(Control.GetLabel(9809))'

    def play(self, state=lambda t: {}, old=False, times=1, during=None):
        """state(t): what the screen is like t seconds after the start. Returns when the window came; self.held is every moment trailers were held."""
        test = self
        self.props, self.settings, self.shown, self.held, self.looks, self.t = {}, set(), [], [], [], 0
        base = {self.START: True, self.MODAL: False, self.VIDEO: False, self.TITLE: True, 'home trailer': False, 'same': True}

        def now():
            return dict(base, **state(self.t))

        def wait(n):
            self.t += n
            if self.props.get('living.hold'):
                self.held.append(self.t)
            if during:
                during(self.t)
            return False

        def vis(what):
            m = re.fullmatch(r'Skin\.HasSetting\((\w+)\)', what)
            return m[1] in self.settings if m else now()[what]

        def change(name, quiet):
            self.assertEqual(self.props.get('living.hold'), '1', 'and none until the look before is back')
            self.looks.append((name, quiet))
        l = types.SimpleNamespace(
            u=types.SimpleNamespace(allowed=lambda: True, same=lambda: now()['same'], tr=lambda n: n,
                                    mon=types.SimpleNamespace(waitForAbort=wait, abortRequested=lambda: False),
                                    home=types.SimpleNamespace(clearProperty=lambda k: self.props.pop(k, None))),
            vis=vis, p=lambda n: ('x' if now()['home trailer'] else '') if n == 'povil.tr.on' else self.props.get(n, ''),
            setp=self.props.__setitem__, get=lambda n: '',
            hold=lambda on: self.props.__setitem__('living.hold', '1') if on else self.props.pop('living.hold', None),
            call=lambda what: self.settings.update(re.findall(r'SetBool\((\w+)\)', what)))
        self.sut = script('hello62', living60=l, xbmc=types.SimpleNamespace(sleep=lambda n: None),
                          xbmcgui=types.SimpleNamespace(WindowXMLDialog=object),
                          deep62=types.SimpleNamespace(FILMS='', known=dict, stem=lambda p: p, where=lambda s: None))

        class Hello:
            def __init__(self, *a):
                self.old = old

            def doModal(self):
                test.shown.append(test.t)
                test.assertTrue(self.films)
                test.assertEqual(test.props.get('living.hold'), '1', 'nothing starts while the window opens')
        self.sut.Hello = Hello
        with mock.patch.dict(sys.modules, look60=types.SimpleNamespace(change=change)):
            for _ in range(times):
                self.sut.main()
        self.assertEqual(self.props, {}, 'nothing is left behind')
        return self.shown

    def test_the_words_cover_nobody(self):
        """The most watched films whose words' side is empty come first; the others only when there is none of them. All of one window have their words on the same side."""
        lines = {'a': 'R01FFFFFF0-', 'b': 'R01FFFFFF0-', 'c': 'L01FFFFFF0-', 'd': 'R01FFFFFF0-', 'e': 'R11FFFFFF0-', 'f': 'R00FFFFFF0-', 'g': 'R01FFFFFF0-', 'h': 'R01FFFFFF0-'}
        rows = {5011: ['a', 'b', 'c', 'd', 'e', 'f', '', 'g', 'x', 'a'], 5021: ['h']}

        def get(what):
            row, n = map(int, re.findall(r'\((\d+)\)', what))
            return dict(enumerate(rows[row])).get(n, '')
        sut = script('hello62', living60=types.SimpleNamespace(get=get), xbmc=types.SimpleNamespace(), xbmcgui=types.SimpleNamespace(WindowXMLDialog=object),
                     deep62=types.SimpleNamespace(FILMS='', known=lambda: lines, stem=lambda p: p, where=lambda s: s != 'g'))
        for free, shown in (({}, ['a', 'b', 'd', 'h']), ({'b': 'R0480'}, ['b']), ({'b': 'R0480', 'd': 'R1480', 'a': 'L0480', 'e': 'R0480', 'f': 'R0480', 'g': 'R0480'}, ['b', 'd']), ({'c': 'L0480'}, ['c'])):
            sut.clocks = lambda: free
            self.assertEqual(sut.films(), shown, free)
        lines.clear()
        self.assertEqual(sut.films(), ['povil/deep/o_movies.jpg'])
        with tempfile.TemporaryDirectory() as folder:
            sut = script('hello62', living60=types.SimpleNamespace(get=get), xbmc=types.SimpleNamespace(), xbmcgui=types.SimpleNamespace(WindowXMLDialog=object),
                         deep62=types.SimpleNamespace(FILMS=folder, known=dict, stem=lambda p: p, where=lambda s: None))
            self.assertEqual(sut.clocks(), {})
            (Path(folder) / 'clock.json').write_text('{"a": "R0480"}', encoding='utf8')
            self.assertEqual(sut.clocks(), {'a': 'R0480'})

    def test_home_asks_at_every_opening_and_one_window_comes(self):
        """A second one starts while the first waits, a third after the answer."""
        self.assertEqual(self.play(times=2, during=lambda t: self.sut.main() if t == 1.25 else None), [6])

    def test_one_that_was_answered_elsewhere_meanwhile_does_not_come(self):
        """Another window of this profile was answered while this one counted its quiet seconds."""
        self.assertEqual(self.play(during=lambda t: self.settings.add('DeepHello') if t == 3 else None), [])

    def test_the_answer_brings_the_look_before(self):
        self.play(old=True)
        self.assertEqual(self.looks, [('onyx3', False)])
        self.assertIn('DeepHello', self.settings)
        self.play()
        self.assertEqual(self.looks, [])
        self.assertIn('DeepHello', self.settings)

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

    def test_the_window_the_home_and_the_trailers_agree(self):
        window = ET.parse(WINDOWS / 'DeepHello62.xml').getroot()
        self.assertEqual({c.get('id') for c in window.iter('control') if c.get('type') == 'button' and c.findtext('label')}, {'6190', '6191'})
        self.assertEqual(window.findtext('defaultcontrol'), '6190', 'the new look is the one that stays when OK is pressed')
        asks = [n for n in ET.parse(SKIN / 'xml/Home.xml').getroot().findall('onload') if 'hello' in n.text]
        self.assertEqual([n.text for n in asks], ['RunScript(special://skin/scripts/hello62.py)'])
        self.assertEqual(sorted(asks[0].get('condition').split(' + ')),
                         ['!Skin.HasSetting(%s)' % n for n in ('DeepHello', 'LivingClassic', 'LivingOnyx3', 'POVILChild')], 'answered once; not on the way to an older look; not a child')
        for path in (BEFORE / 'xml/Home.xml', opened('classic') / 'xml/Home.xml'):
            self.assertNotIn('hello', text(path), 'the older looks greet nobody')
        for path, names in ((SKIN / 'xml/Timers.xml', ('hold', 'look')), (opened('classic') / 'xml/Timers.xml', ('look',))):
            timers = {t.findtext('name'): t.findtext('start') for t in ET.parse(path).getroot().iter('timer')}
            last = timers['povil_trailer'].split(' + ')[-2:]
            for name in names:
                self.assertIn('String.IsEmpty(Window(home).Property(living.%s))' % name, last)
            self.assertTrue(timers['povil_trailer_stop'].endswith(' | !String.IsEmpty(Window(home).Property(living.look))]'), 'a switch of the look stops one')


of_the_look_before(globals(),
                   'Loop.test_the_older_outlines_wait_until_the_home_stands_still',
                   'Press.test_whoever_waits_is_told_so',
                   'Secret.test_the_home_looks_at_the_row_and_not_at_what_has_the_focus',
                   'Secret.test_the_page_of_an_episode_shows_no_still_until_it_is_asked_to',
                   'Waiting.test_the_words_come_after_the_stage',
                   'Waiting.test_nothing_is_said_and_no_trailer_shows_before_there_is_a_list',
                   'Sharp.test_a_film_nobody_steps_out_of_is_shown_so_as_a_whole',
                   'Sharp.test_the_loop_asks_for_it_after_a_second_and_not_while_the_films_pass',
                   'Sharp.test_whoever_stands_in_front_moves_as_one_with_the_picture_behind',
                   'Reading.test_the_line_is_written_wherever_the_stage_stands',
                   'Words.test_a_name_that_is_let_into_its_box_is_drawn_whole',
                   'Waiting.test_nothing_is_called_by_a_name_that_is_not_its_own',
                   'Waiting.test_the_sign_that_it_is_coming_stands_below_the_stage',
                   'Wall.test_what_is_told_is_what_the_window_asks',
                   'Welcome.test_the_window_the_home_and_the_trailers_agree')


if __name__ == '__main__':
    unittest.main()
