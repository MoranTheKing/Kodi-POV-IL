"""Onyx 3: the living look. The home is one hall: the row on stage stands in the middle of the screen, drawn as slabs
around its chosen title, and the real lists behind it are invisible engines (keys, content, clicks). Since the characters
step out of the picture (test_onyx_stage.py) it ships beside the new look (looks/onyx3), and so does the one before it
(looks/classic): each is one press away, packed (onyx_looks.py). What each test keeps was found on a real Kodi 21 screen.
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

from onyx_looks import opened
from onyx_windows import window

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / 'skin.povil.onyx'
XML = SKIN / 'xml'
CLASSIC = opened('classic')
ONYX3 = opened('onyx3')
ONYX4 = opened('onyx4')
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


def was(rel):
    """A file of version 3's look: beside the new one where they differ."""
    return next((look / rel for look in (ONYX3, ONYX4) if (look / rel).is_file()), SKIN / rel)


def number(control, tag):
    value = control.findtext(tag) or '0'
    return int(value) if re.match(r'-?\d+$', value) else 0


class Hall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = ET.parse(was('xml/Home.xml')).getroot()
        cls.old = ET.parse(CLASSIC / 'xml/Home.xml').getroot()
        cls.includes = ET.parse(was('xml/Includes_POVIL_Home.xml')).getroot()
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
        home, includes = text(was('xml/Home.xml')), text(was('xml/Includes_POVIL_Home.xml'))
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
        self.assertEqual(text(was('xml/Home.xml')).count('studio.last0)]'), 1, 'and nowhere else')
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
                self.assertTrue(was('media/povil/living/%s%d.png' % (kind, n)).is_file(), (kind, n))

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
        self.assertEqual(actions(self.old) - actions(self.home) - {'RunScript(special://skin/scripts/look60.py,%s)' % look for look in ('living', 'onyx3')}, set())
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
            now = next((look / rel for look in (ONYX3, ONYX4, SKIN) if (look / rel).is_file()), None)
            if now:
                self.assertNotEqual(now.read_bytes(), (CLASSIC / rel).read_bytes(), '%s is kept twice for nothing' % rel)
            else:              # (the pictures of its children's room, which it used to borrow from the Wizard's folder)
                self.assertEqual(rel.parts[:3], ('media', 'povil', 'profile-ui'), rel)
        for look, after, least in ((ONYX3, (ONYX4, SKIN), 30), (ONYX4, (SKIN,), 200)):
            kept = [f.relative_to(look) for f in look.rglob('*') if f.is_file()]
            self.assertGreater(len(kept), least)
            for rel in kept:
                self.assertNotIn(rel.parts[0], ('addon.xml', 'fonts', 'changelog.txt', 'looks'), rel)
                self.assertNotEqual(rel.as_posix(), 'scripts/look60.py', 'one switch for all of them')
                now = next((other / rel for other in after if (other / rel).is_file()), None)
                if now:
                    self.assertNotEqual(now.read_bytes(), (look / rel).read_bytes(), '%s is kept twice for nothing' % rel)
                else:          # (it stays where it is when the viewer comes back: so nothing Kodi opens by itself)
                    self.assertFalse(rel.name.startswith('Custom_'), '%s: a window of the older look alone' % rel)
        # every Home says which look it is, and asks for the two others when the profile that opens chose one of them
        for look, home in (('living', XML / 'Home.xml'), ('onyx4', ONYX4 / 'xml/Home.xml'), ('onyx3', ONYX3 / 'xml/Home.xml'), ('classic', CLASSIC / 'xml/Home.xml')):
            self.assertEqual(re.findall(r'<window\b[^>]*\spovil_look="(\w+)"', text(home)), [look])
            asks = {n.text[n.text.index(',') + 1:-1]: n.get('condition') for n in ET.parse(home).getroot().findall('onload') if 'look60.py,' in n.text}
            asks.pop('resume')
            want = {'living': '!Skin.HasSetting(LivingClassic) + !Skin.HasSetting(LivingOnyx3) + !Skin.HasSetting(LivingOnyx4)',
                    'onyx4': '!Skin.HasSetting(LivingClassic) + !Skin.HasSetting(LivingOnyx3) + Skin.HasSetting(LivingOnyx4)',
                    'onyx3': '!Skin.HasSetting(LivingClassic) + Skin.HasSetting(LivingOnyx3)', 'classic': 'Skin.HasSetting(LivingClassic)'}
            self.assertEqual(asks, {k: v for k, v in want.items() if k != look})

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
        for folder in (XML, CLASSIC / 'xml', ONYX3 / 'xml', ONYX3 / 'resources', SKIN / 'resources'):
            for f in folder.rglob('*.xml'):
                body = text(f)
                self.assertNotIn('System.HasTouch', body, f)
                self.assertIsNone(re.search(r'Skin\.TimerElapsed\(', body), f)
                if f.name not in ('MyFavourites.xml', 'MyGames.xml', 'MyMusicNav.xml', 'MyVideoNav.xml'):
                    # (there it has always been "true"; changing it would hide a panel under every dialog)
                    self.assertNotIn('System.HasModalDialog', body, f)

    def test_an_empty_row_asks_twice_more_in_both_looks(self):
        for path in (XML / 'Timers.xml', CLASSIC / 'xml/Timers.xml', was('xml/Timers.xml')):
            retries = [t for t in ET.parse(path).getroot().iter('timer') if (t.findtext('name') or '').startswith('povil_retry_')]
            self.assertEqual(len(retries), 34)
            for timer in retries:
                self.assertTrue(timer.findtext('stop').startswith('Integer.IsGreaterOrEqual(Skin.TimerElapsedSecs(%s),3) | ' % timer.findtext('name')))


class Scripts(unittest.TestCase):
    def test_every_script_reads_as_python_3_8(self):
        for f in [*(SKIN / 'scripts').glob('*6[0-9].py'), *(ONYX3 / 'scripts').glob('*.py')]:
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


if __name__ == '__main__':
    unittest.main()
