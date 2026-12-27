"""Onyx 5, "the giants": the home, the page of a film, the lists and the player in the new world.

How the figures and the names are drawn is in test_onyx5_drawing.py, the features for the evening in test_onyx5_evening.py and
the screens that are wider than sixteen to nine in test_onyx5_wide.py."""
import importlib.util
import re
import shutil
import struct
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import kodi_command_for_tests
from onyx_looks import opened, whole
from onyx_windows import flat, window

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / 'skin.povil.onyx'
XML = SKIN / 'xml'
WINDOWS = SKIN / 'resources/skins/Default/1080i'
BAR = '\u00a6'                                   # between the parts of a line the skin says to five5.py
NEW = (SKIN / 'scripts/five5.py').exists()
CHILD = 'Skin.HasSetting(POVILChild)'
TRAILER = ('Player.HasVideo', '!String.IsEmpty(Window(home).Property(povil.tr.on))', 'String.IsEqual(Window(home).Property(povil.tr.on),Window(home).Property(povil.tr.ask))')


def windows(folder=SKIN):
    """Every window of the skin: its own, those of its scripts, and those it lays into the add-ons."""
    return [*sorted((folder / 'xml').glob('*.xml')), *sorted((folder / 'resources').rglob('*.xml'))]


def above(root, control):
    """All that has to be true for this control to be seen, from the window down to it."""
    up, told = {c: p for p in root.iter() for c in p}, []
    while control is not None:
        told[:0] = [v.text or '' for v in control.findall('visible')]
        control = up.get(control)
    return told


def spelled(root, condition, deep=0):
    """The condition with every hidden question of this window (a picture nobody sees, so that Kodi works the answer out once a frame) written out."""
    if not deep:
        spelled.asks = {c.get('id'): ' + '.join(v.text or '' for v in c.findall('visible')) for c in root.iter('control') if re.match(r'8[78]\d{4}$', c.get('id') or '')}
    return re.sub(r'Control\.IsVisible\((8[78]\d{4})\)', lambda m: '[%s]' % spelled(root, spelled.asks.get(m[1], ''), deep + 1) if deep < 5 else m[0], condition)


def words(variable):
    return [(v.get('condition') or '', v.text or '') for v in variable.findall('value')]


@unittest.skipUnless(NEW, 'the skin here is older than Onyx 5')
class Skin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = flat(ET.parse(XML / 'Home.xml').getroot())
        cls.said = {v.get('name'): v for v in ET.parse(XML / 'Includes_POVIL_Home.xml').getroot().iter('variable')}
        cls.ids = {}
        for c in cls.home.iter('control'):
            if c.get('id'):
                cls.ids.setdefault(c.get('id'), c)


class NothingIsLost(Skin):
    def test_whatever_could_be_pressed_before_can_be_pressed_now(self):
        """A new drawing takes no button away: every action of version 4 is somewhere in version 5."""
        def presses(folder):
            return {re.sub(r'\s+', ' ', e.text.strip()) for p in windows(folder) for e in ET.parse(p).getroot().iter('onclick') if (e.text or '').strip()}
        before, now = presses(whole('onyx4')), presses(SKIN)
        self.assertGreater(len(before), 1000)
        # (two switches of the settings have a new name, so that what somebody chose for the older drawing does not come along)
        self.assertEqual({a for a in before - now if not re.search(r'NoFocusBox|FocusBoxPlainText', a)}, set())

    def test_the_home_shows_all_that_is_known_of_a_title(self):
        source = ET.tostring(self.home, encoding='unicode')
        for site in ('imdb', 'tmdb', 'meta', 'letterboxd', 'trakt'):
            self.assertIn('povil/ratings/%s.png' % site, source)
        for site in ('imdb', 'tomato', 'popcorn', 'meta', 'letterboxd', 'trakt', 'avg'):
            self.assertRegex(source, r'povil\.rt\.%s\b' % site, 'the rating of ' + site)
        for what in ('$VAR[POVIL_HeroMeta]', '$VAR[POVIL_HeroPlot]', '$INFO[System.Time]', '$INFO[Window(home).Property(studio.remain)', 'דירוג הבילד השבוע', 'ממוצע הדירוגים', 'כבר ראיתם', '$INFO[Window(home).Property(five.out1)]'):
            self.assertTrue(what in source or any(what in ''.join(v.text or '' for v in x.iter('value')) for x in self.said.values()), what)

    def test_every_tab_and_every_row_has_its_place(self):
        bar = self.ids['9000']
        self.assertEqual({i.get('content')[10:] for i in bar.iter('include')} >= {'movies', 'tv', 'continue', 'israeli', 'live', 'kids', 'favourites', 'search', 'settings'}, True)
        for row in (5011, 5021, 5031, 5041, 5042, 5051, 5061, 5071, 5072, 5081, 5091, 5101, 5102, 5103):
            self.assertIn(str(row), self.ids)

    def test_nothing_is_carried_that_nobody_can_ever_see(self):
        """The drawing of version 4 had stayed in these three behind a condition that is never true: 1,900 controls Kodi asked about in every frame."""
        for name, on in (('Home.xml', '871000'), ('DialogVideoInfo.xml', '871000'), ('View_POVIL.xml', None)):
            root = ET.parse(XML / name).getroot()
            never = ['!Control.IsVisible(%s)' % on] if on else ['!Control.IsVisible(%d)' % n for n in (871000, 876000, 881000)]
            kept = [c.get('description') or c.get('id') for c in root.iter('control') for v in c.findall('visible') if v.text in never or v.text == 'false']
            self.assertLessEqual(len(kept), 6, (name, kept))          # (what something that is seen still asks for)


class WhoStandsThere(Skin):
    def said_in(self, path, text):
        """Every line this text box may say: a variable stands for its values, and one of them may be another variable."""
        name = re.match(r'\$VAR\[(\w+)\]$', text)
        if not name:
            return [text]
        here = [v for v in ET.parse(path).getroot().iter('variable') if v.get('name') == name[1]] or [self.said[name[1]]]
        return [line for _c, t in words(here[0]) if t for line in self.said_in(path, t)]

    def test_the_script_reads_a_text_box_and_never_a_label(self):
        """Kodi 21 can fall over a label whose text a script asks for while the screen is being drawn (22-25 Dec 2026). A text box is safe."""
        found = 0
        for path in windows():
            for c in ET.parse(path).getroot().iter('control'):
                if c.get('id') in ('871011', '871990', '871991'):
                    self.assertEqual((c.get('type'), number(c, 'left') < -1000), ('textbox', True), path.name)
                    found += 1
        self.assertGreater(found, 60)

    def test_every_window_says_it_in_the_same_form(self):
        seen = set()
        for path in windows():
            for c in ET.parse(path).getroot().iter('control'):
                if c.get('id') == '871011':
                    for line in self.said_in(path, c.findtext('label') or ''):
                        parts = line.split(BAR)
                        if parts[0].startswith('$'):          # (the script of the window says it: hello5.py)
                            continue
                        self.assertRegex(parts[0], r'^[a-z]+\d*$', (path.name, line))
                        self.assertGreaterEqual(len(parts), 4, (path.name, line))
                        seen.add(parts[0])
        self.assertLessEqual({'film', 'page', 'like', 'eps', 'folder', 'list', 'gate'}, seen)

    def test_whoever_is_shown_is_the_one_that_was_drawn_for_this_picture(self):
        """A figure is asked for only where something says that it is ready, never by its name alone: a file that is not there yet is an error a frame."""
        for path in windows():
            root = ET.parse(path).getroot()
            for c in root.iter('control'):
                t = c.findtext('texture') or ''
                if 'special://temp/onyx5/' in t and '$INFO' in t:
                    self.assertTrue(any(re.search(r'five\.|871\d{3}|87[36]\d{3}|88\d{4}', v) for v in above(root, c)), (path.name, t))


class TheTrailer(Skin):
    def test_it_shows_on_the_sky_only_for_the_title_in_front(self):
        for name, least in (('Home.xml', 1), ('View_POVIL.xml', 2)):
            root = flat(ET.parse(XML / name).getroot())
            places = [c for c in root.iter('control') if c.get('type') == 'videowindow']
            self.assertGreaterEqual(len(places), least, name)
            for c in places:
                rules = spelled(root, ' + '.join(above(root, c)))
                for part in TRAILER:
                    self.assertIn(part, rules, (name, c.get('id')))
                box = c.find('hitrect')
                self.assertTrue(box is None or int(box.get('w')) <= 1, 'a tap is not "to the full screen"')

    def view(self, name):
        root = ET.parse(XML / 'View_POVIL.xml').getroot()
        return next(flat(i) for i in root.iter('include') if i.get('name') == name)

    def test_the_episodes_stand_before_it_until_it_has_the_whole_screen(self):
        """One trailer runs for a whole season. Until 5.0.1 the pictures of the episodes went when it began and no key brought them back."""
        view = self.view('View_55_POVIL')
        named = {c.get('description'): c for c in view.iter('control') if c.get('description')}
        order = [c for c in view.iter('control')]
        self.assertLess(order.index(named['the sky is a screen']), order.index(named['the episodes']))
        self.assertLess(order.index(named['the episodes']), order.index(named['nearest']), 'the name still falls before them')
        self.assertTrue(any(c is named['screens'] for c in named['the episodes'].iter('control')))
        up = {c: p for p in view.iter() for c in p}
        gone, c = [], named['screens']
        while c is not named['stage 5']:
            gone += [a for a in c.findall('animation') if 'povil.tr' in spelled(view, a.get('condition') or '') or 'povil_trailer' in spelled(view, a.get('condition') or '')]
            c = up[c]
        away = [a for a in gone if any(e.get('type') == 'fade' and e.get('end') == '0' or e.get('type') == 'slide' and e.get('end', '').endswith(',980') for e in a.iter('effect'))]
        self.assertTrue(away)
        for a in away:
            self.assertIn('Skin.TimerIsRunning(povil_trailer_alone)', spelled(view, a.get('condition')), 'they went as soon as the trailer began')
            self.assertNotEqual(a.get('reversible'), 'false', 'a key brings them back')
        names = spelled(view, ' + '.join(v.text for v in named['names'].findall('visible')))
        self.assertIn('Skin.TimerIsRunning(povil_trailer_alone)', names)

    def test_the_name_of_the_episode_beside_is_said_once_and_as_it_is(self):
        """Many an episode is called "episode 4" and nothing else, and that stands over it already. And POV paints the title of one that is still to come."""
        view = self.view('View_55_POVIL')
        boxes = {c.get('id'): c.findtext('label') or '' for c in view.iter('control') if c.get('type') == 'textbox'}
        named = next(c for c in view.iter('control') if c.get('description') == 'names')
        lines = [words(self.said[re.match(r'\$VAR\[(\w+)', c.findtext('label')).group(1)]) for c in named.iter('control') if c.get('type') == 'textbox']
        for n in (-1, 1):
            a = 'Container(55).ListItem(%d).' % n
            line = next(l for l in lines if any(a in text for _, text in l))
            own = [(c, t) for c, t in line if 'povil_episode_name' in c + t]
            number = re.search(re.escape('String.IsEqual(%sProperty(povil_episode_name),Control.GetLabel(' % a) + r'(\d+)\)', own[0][0])
            self.assertEqual((boxes[number.group(1)], own[0][1]), ('\u05e4\u05e8\u05e7 $INFO[%sEpisode]' % a, ''))
            self.assertIn('String.IsEqual(%sTitle,Control.GetLabel(%s))' % (a, number.group(1)), own[0][0], 'without the Wizard there is only the title')
            self.assertEqual(own[1][1], '$INFO[%sProperty(povil_episode_name)]' % a)
            self.assertLess(line.index(own[1]), next(k for k, (_, t) in enumerate(line) if 'Title' in t))

    def test_the_number_of_an_episode_is_not_said_a_second_time_as_its_name(self):
        """"Season 1, episode 4, episode 4": the player, its pause, the window of the subtitles and the page of an episode."""
        for name, title, of in (('F5own_player', 'VideoPlayer.Title', 'VideoPlayer'), ('F5own_item', 'ListItem.Title', 'ListItem')):
            line = words(self.said[name])
            self.assertEqual(line[-1], ('', '$INFO[%s,  \u00b7  ]' % title))
            self.assertEqual(line[-2], ('String.StartsWith(%s,\u05e4\u05e8\u05e7) + String.EndsWith(%s,%s.Episode)' % (title, title, of), ''))
        used = 0
        for file in [*XML.glob('*.xml'), *(SKIN / 'resources').rglob('*.xml')]:
            text = file.read_text(encoding='utf8')
            self.assertNotRegex(text, r'\$INFO\[(VideoPlayer|ListItem)\.Episode,[^\]]*\]\$INFO\[\1\.Title', file.name)
            used += text.count('$VAR[F5own_')
        self.assertGreater(used, 3)

    def test_a_finger_finds_what_stands_there_while_it_plays(self):
        for name, sides in (('View_51_POVIL', 'trailer'), ('View_55_POVIL', 'alone')):
            view = self.view(name)
            touch = next(c for c in view.iter('control') if c.get('description') == 'touch 5')
            whole = spelled(view, ' + '.join(v.text for v in touch.findall('visible')))
            self.assertIn('povil_trailer_alone', whole)
            buttons = {}
            for c in touch.iter('control'):
                if c.get('type') == 'button':
                    does = ' '.join(e.text for e in c.findall('onclick'))
                    buttons[does] = ' + '.join(x for x in above(touch, c)[1:] if x)
            step = [k for k in buttons if 'Control.Move' in k]
            self.assertEqual(len(step), 4, name)
            for does, when in buttons.items():
                if does in step:
                    numbers = re.findall(r'!Control\.IsVisible\((\d+)\)', when)
                    self.assertEqual(['trailer' if n.endswith('14') else 'alone' for n in numbers], [sides], (name, does))
                else:
                    self.assertNotRegex(when, r'IsVisible\(87\d\d1[45]\)', '%s: "%s" is there as long as the list is' % (name, does))

    def test_what_it_is_about_stands_beside_a_trailer_that_has_the_screen(self):
        """On the home the world of the giants was drawn over these words (5.0.0)."""
        for root in (self.home, self.view('View_51_POVIL'), self.view('View_55_POVIL')):
            order = [c.get('description') for c in root.iter('control')]
            self.assertLess(order.index('the sky is a screen'), order.index('plot card text'))
            self.assertLess(order.index('nearest'), order.index('plot card text'))


class WholeLines(Skin):
    """Kodi draws the upper part of one line more in a box that is a little higher than its lines, and cuts the feet of the last one in a box that is a little lower."""

    def test_no_box_of_text_cuts_a_line(self):
        tall = {}
        for font in next(ET.parse(XML / 'Font.xml').getroot().iter('fontset')).iter('font'):
            path = SKIN / 'fonts' / font.findtext('filename')
            if font.findtext('name').startswith('povil_') and path.is_file():
                data = path.read_bytes()
                at = {data[12 + 16 * k:16 + 16 * k]: struct.unpack('>I', data[20 + 16 * k:24 + 16 * k])[0] for k in range(struct.unpack('>H', data[4:6])[0])}
                units = struct.unpack('>H', data[at[b'head'] + 18:at[b'head'] + 20])[0]
                up, down, gap = struct.unpack('>hhh', data[at[b'hhea'] + 4:at[b'hhea'] + 10])
                tall[font.findtext('name')] = (up - down + gap) / units * float(font.findtext('size')) * float(font.findtext('linespacing') or 1)
        self.assertGreater(len(tall), 10)
        seen, cut = 0, []
        for path in windows():
            if path.name.startswith('Includes'):
                continue
            for c in ET.parse(path).getroot().iter('control'):
                line = tall.get(c.findtext('font') or '')
                if c.get('type') != 'textbox' or not line or BAR in (c.findtext('label') or '') or not re.match(r'\d+$', c.findtext('height') or ''):
                    continue
                lines = int(c.findtext('height')) / line
                if lines < 1.5:
                    continue
                seen += 1
                if .20 < lines % 1 < .93:
                    cut.append((path.name, c.findtext('font'), c.findtext('height'), round(lines, 2), (c.findtext('label') or '')[:40]))
        self.assertGreater(seen, 60)
        self.assertEqual(cut, [])


class Secrets(Skin):
    """"Without spoilers": of an episode nobody has seen yet there is no picture, no name and no story until it is asked for."""
    def test_on_the_page(self):
        poster = words(next(v for v in self.said.values() if v.get('name') == 'IF5pgpo'))
        for when, what in poster:
            if 'poster' not in what and what:
                self.assertIn('!Skin.HasSetting(StudioPrivacy) | !String.IsEqual(ListItem.DBType,episode)', when, what)
        self.assertIn('$INFO[ListItem.Art(thumb)]', [t for _c, t in poster], 'the add-on for Israeli programmes has nothing else')

    def test_in_the_line_of_the_home(self):
        """The name of an episode stands beside its season and number. deep62.py marks a line that is a secret with a star, and tells the name alone only without one."""
        source = (SKIN / 'scripts/deep62.py').read_text(encoding='utf-8')
        self.assertIn("home.setProperty('five.en', '' if ep[:1] == '*' else ", source)
        told = [(c, t) for v in self.said.values() for c, t in words(v) if 'Property(five.en)' in t]
        self.assertTrue(told)
        for c, _t in told:
            self.assertIn('String.IsEqual(Control.GetLabel(7760),Window(home).Property(d.for))', c, 'never the one of the title before')

    def test_the_words_over_a_neighbour_that_is_a_secret(self):
        names = [v for n, v in self.said.items() if 'F5enn_' in n]
        self.assertGreaterEqual(len(names), 2)
        for v in names:
            when, what = words(v)[0]
            self.assertTrue(when.startswith('Skin.HasSetting(StudioPrivacy) + !Integer.IsGreater(Container(55).ListItem') and what == '', when)


class WhoIsChosen(Skin):
    """A viewer, 26 Dec 2026: "the one I am on is not set apart enough from the others, all those figures confuse the eye".
    Since then colour and light are only where somebody is: the others are of grey stone, smaller, and deep in the air."""
    @staticmethod
    def rests(control, kind):
        """What the control has while nothing moves: 100, or what its own standing animation says."""
        for a in control.findall('animation'):
            for e in ([a] if a.get('effect') else a.findall('effect')):
                if a.get('condition') == 'true' and (e.get('effect') or e.get('type')) == kind and e.get('start') == e.get('end'):
                    return float(e.get('start'))
        return 100.

    def test_whoever_is_not_chosen_is_smaller_and_paler_the_farther_the_more(self):
        ranges = [c for c in self.home.iter('control') if re.match(r'range \d$', c.get('description') or '')]
        self.assertGreater(len(ranges), 3)
        for r in ranges:
            places = {int(c.get('description')[6:]): c for c in r if (c.get('description') or '').startswith('place ')}
            self.assertEqual(sorted(places), list(range(-4, 5)))
            size = {n: self.rests(c, 'zoom') for n, c in places.items()}
            clear = {n: self.rests(c.find('control'), 'fade') for n, c in places.items()}
            self.assertEqual((size[0], clear[0]), (100, 100))
            for n in range(1, 5):
                self.assertEqual((size[n], clear[n]), (size[-n], clear[-n]))
                self.assertLess(size[n], size[n - 1])
                self.assertLess(clear[n], clear[n - 1])
            self.assertTrue(size[1] <= 75 and clear[1] <= 80, (size[1], clear[1]))
            air = [c for c in r if c.get('type') == 'image' and c.findtext('texture')]
            self.assertEqual(len(air), 1, 'one veil between the far ones and the near ones')

    def test_the_whole_range_is_behind_the_air_and_the_chosen_one_before_it(self):
        order = [c.get('description') or '' for c in self.home.iter('control')]
        air, light, giant = order.index('the air'), order.index('the light behind whoever is chosen'), order.index('the giant')
        self.assertLess(max(i for i, d in enumerate(order) if re.match(r'range \d$', d)), air)
        self.assertTrue(air < light < giant, (air, light, giant))

    def test_the_drawing_knows_where_the_names_of_those_beside_are_written(self):
        """A name is not shown where it would lie on somebody's face. Who has somebody there is said by the drawing, where that is by the skin: both must mean the same spot."""
        script = (SKIN / 'scripts/draw5.py').read_text(encoding='utf-8')
        said = {n: [int(x) for x in at.split(',')] for n, at in re.findall(r"\('([a-d])', \(([\d, ]+)\)\)", script)}
        self.assertEqual(sorted(said), list('abcd'))

        def seat(n):
            place = next(c for c in self.home.iter('control') if c.get('description') == 'place %d' % n)
            for e in place.iter('effect'):
                if e.get('type') == 'slide' and e.get('start') == e.get('end'):
                    return [float(x) for x in e.get('start').split(',')] + [self.rests(place, 'zoom') / 100]
            for e in place.findall('animation'):
                if e.get('effect') == 'slide' and e.get('condition') == 'true' and e.get('start') == e.get('end'):
                    return [float(x) for x in e.get('start').split(',')] + [self.rests(place, 'zoom') / 100]
            return [0, 0, self.rests(place, 'zoom') / 100]
        names = next(c for c in self.home.iter('control') if c.get('description') == 'names 0')
        shades = [next(x for x in c.iter('control') if (x.findtext('texture') or '').endswith('shade.png')) for c in names.findall('control')]
        self.assertEqual(len(shades), 4)
        for who, n, shade in (('a', -1, shades[0]), ('c', 0, shades[1]), ('d', 0, shades[2]), ('b', 1, shades[3])):
            dx, dy, z = seat(n)
            x, y, w, h = (float(shade.findtext(k)) for k in ('left', 'top', 'width', 'height'))
            x0, y0, x1, y1 = said[who]
            self.assertAlmostEqual((x + w / 2 - 960 - dx) / z + 620, (x0 + x1) / 2, delta=20, msg=who)
            self.assertAlmostEqual((y + h / 2 - 850 - dy) / z + 850, (y0 + y1) / 2, delta=20, msg=who)

    def test_the_chosen_one_steps_out_of_the_poster_in_colour(self):
        """On a slow device every part takes seconds. The poster stands until the giant is there, and the giant is drawn first: nobody is of stone where the eye rests."""
        script = (SKIN / 'scripts/five5.py').read_text(encoding='utf-8')
        order = re.search(r"^ALL = '(\w+)'", script, re.M)[1]
        self.assertEqual((sorted(order), order[0]), (sorted('btsw'), 'b'))
        flash = [c for c in self.home.iter('control') if c.get('description') == 'somebody steps out']
        self.assertEqual(['Property(five.b)' in spelled(self.home, c.findtext('visible')) for c in flash], [True], 'the light comes with the giant')
        self.assertEqual([(x.get('condition'), x.get('reversible')) for c in flash for x in c.findall('animation') if x.get('type') == 'Visible'], [(None, 'false')],
                         'it runs out behind a step too: with a condition it stood there in full for a moment when the step was over')
        seen = 0
        for r in (c for c in self.home.iter('control') if re.match(r'range \d$', c.get('description') or '')):
            for place in (c for c in r if (c.get('description') or '').startswith('place ')):
                n = int(place.get('description')[6:])
                tower = next(c for c in place.iter('control') if c.get('description') == 'tower')
                falls = spelled(self.home, tower.findtext('visible') or '')
                self.assertIn('Property(five.s)', falls)
                self.assertEqual('Property(five.b)' in falls, n == 0, (r.get('description'), n))
                seen += 1
        self.assertGreater(seen, 30)

    def test_things_of_gold_stay_in_the_dusk_behind_a_menu(self):
        """Kodi asks what stands in the attribute of a texture of the dialog that is open at the moment: behind every menu all of them shone."""
        seen = 0
        for path in windows():
            text = path.read_text(encoding='utf-8')
            seen += len(re.findall(r'<colordiffuse>\$VAR\[\w*F5dusk_\w+\]</colordiffuse>', text))
            self.assertNotRegex(text, r'colordiffuse="\$VAR\[\w*F5dusk', path.name)
        self.assertGreater(seen, 90)


class LetsGo(Skin):
    """Kodi plays a movement "while this is so" backwards when it no longer is, and then leaves it at its first value.

    With one value for start and end that means: for ever. A film that came to the place of a golden thing stayed too small, and a
    skin that had once been on a phone stayed narrow on a television."""

    def test_no_place_keeps_what_it_held(self):
        seen, kept = 0, []
        for path in windows():
            for a in ET.parse(path).getroot().iter('animation'):
                if (a.get('type') or a.text or '').strip() != 'Conditional' or (a.get('condition') or 'true') == 'true':
                    continue
                effects = [a] if a.get('effect') else a.findall('effect')
                still = lambda e: ('100', '100,100') if (e.get('effect') or e.get('type')) in ('zoom', 'fade') else ('0', '0,0', None)
                if effects and all(e.get('start') == e.get('end') for e in effects) and any(e.get('start') not in still(e) for e in effects):
                    seen += 1
                    if a.get('reversible') != 'false':
                        kept.append((path.name, a.get('condition'), effects[0].get('start')))
        self.assertEqual(kept, [])
        self.assertGreater(seen, 1000)


class OnceAndOver(Skin):
    """A puff of dust, a ring, a flash: once, and gone.

    Kodi keeps a window and forgets its movements. When it opens again, what is there from the first picture on stands as if it had none:
    the dust under the name stayed behind the player's buttons from the second time on. So each of them says besides how it rests."""
    def test_what_ends_with_nothing_rests_with_nothing(self):
        seen, left = 0, []
        for path in windows():
            for c in ET.parse(path).getroot().iter('control'):
                a = c.findall('animation')
                parts = lambda x: [x] if x.get('effect') else x.findall('effect')
                kind = lambda x: x.get('type') or (x.text or '').strip()
                once = [x for x in a if kind(x) == 'Visible' and any((e.get('type') or e.get('effect')) == 'fade' and (e.get('end') or '100') == '0' for e in parts(x))]
                if not once or any(kind(x) == 'WindowOpen' for x in a):
                    continue
                seen += 1
                last = max(int(float(e.get('delay') or 0) + float(e.get('time') or 0)) for x in once for e in parts(x))
                if not any(kind(x) == 'Conditional' and x.get('condition') == c.findtext('visible') and x.get('reversible') == 'false' and x.get('start') == '100' and x.get('end') == '0' and int(x.get('delay') or 0) >= last for x in a):
                    left.append((path.name, c.get('description') or c.get('id')))
        self.assertEqual(left, [])
        self.assertGreater(seen, 60)


class SaidOnce(Skin):
    """When the next episode comes: on the right with its own thing of gold, or on the left above the ring. Never both, and never one for a moment and then the other."""
    def test_the_left_one_waits_until_the_right_one_has_nothing_to_say(self):
        told = [c for c in self.home.iter('control') if c.get('type') == 'label' and (c.findtext('label') or '') == '$INFO[Window(home).Property(studio.air32)]']
        self.assertEqual(len(told), 1)
        asked = {c.get('id'): c.findtext('visible') or '' for c in self.home.iter('control') if c.get('id')}
        when = ' + '.join(above(self.home, told[0]))
        when += ' '.join(asked.get(n, '') for n in re.findall(r'Control\.IsVisible\((\d+)\)', when))
        self.assertIn('Property(five.outno)', when)
        self.assertIn("tell('outno', here.fan if ", (SKIN / 'scripts/five5.py').read_text(encoding='utf-8'))


class WhoseMinutes(Skin):
    """How long is left of a film that was begun is worked out by a script, a moment after the eye rests on it. It is shown under that film only: a title the script knows nothing of got the minutes of the one before."""
    def test_what_the_script_worked_out_says_whose_it_is(self):
        script = (SKIN / 'scripts/onyx21.py').read_text(encoding='utf-8')
        self.assertEqual(script.count("setp('studio.of',token[2])"), 1)
        for later in ("setp('studio.air32',event)", "setp('studio.remain',", "setp('studio.eta',"):
            self.assertLess(script.index("setp('studio.of',"), script.index(later), later)

    def test_and_it_is_shown_under_that_title_only(self):
        whose = [c.get('id') for c in self.home.iter('control') if 'ListItem.FolderPath,Window(home).Property(studio.of)' in (c.findtext('visible') or '')]
        self.assertEqual(len(whose), 1)
        asks = 'Control.IsVisible(%s)' % whose[0]
        seen = 0
        for path in windows():
            root = ET.parse(path).getroot()
            for v in root.iter('value'):
                if re.search(r'studio\.(remain|eta|air32)', v.text or ''):
                    seen += 1
                    self.assertIn(asks, v.get('condition') or '', path.name)
            for c in root.iter('control'):
                if re.search(r'studio\.(remain|eta|air32)', c.findtext('label') or '') and 'false' not in above(root, c):          # (one that is never shown is there to be read first)
                    seen += 1
                    self.assertIn(asks, ' + '.join(above(root, c)), path.name)
        self.assertEqual(seen, 2)


class LongNames(Skin):
    """Where a line is too short Kodi writes "..." and in Hebrew it is the beginning of the name that goes. So a text box nobody sees takes every big name first, and one that needs more than a line there is written smaller, in two."""
    BIG = {'lv_hero': 104, 'lv_h1': 76, 'povil_hero': 68, 'povil_row_title': 31}

    def test_no_big_name_loses_its_beginning(self):
        rulers, names = [], 0
        for path in windows():
            root = ET.parse(path).getroot()
            for g in root.iter('control'):
                if g.get('description') != 'the name in plain letters':
                    continue
                boxes = {c.get('id'): c for c in g.iter('control') if c.get('type') == 'textbox' and (c.get('id') or '').startswith('8791')}
                rulers += boxes
                labels = [c for c in g.iter('control') if c.get('type') == 'label' and '$' in (c.findtext('label') or '') and (c.findtext('font') in self.BIG or c.findtext('wrapmultiline'))]
                asked = {}
                for c in labels:
                    when = ' + '.join(v.text or '' for v in c.findall('visible'))
                    n = re.findall(r'(!?)Integer\.IsGreater\(Container\((\d+)\)\.NumPages,1\)', when)
                    self.assertEqual(len(n), 1, (path.name, c.findtext('label')))
                    asked.setdefault(n[0][1], {})[n[0][0]] = c
                for i, two in asked.items():
                    names += 1
                    ruler, one, long_ = boxes[i], two['!'], two['']
                    for tag in ('width', 'font', 'label'):
                        self.assertEqual(ruler.findtext(tag), one.findtext(tag), (path.name, tag))
                    size = self.BIG[one.findtext('font')]
                    self.assertTrue(1.5 * size < float(ruler.findtext('height')) < 2.2 * size, 'one line fits into it and two do not')
                    self.assertEqual((ruler.findtext('textcolor')[:2], one.findtext('wrapmultiline'), long_.findtext('wrapmultiline')), ('00', None, 'true'))
                    self.assertLessEqual(self.size(long_.findtext('font')), size)
        self.assertGreater(names, 20)
        self.assertEqual(len(rulers), len(set(rulers)), 'the views of one window stand in several files: every one has a number of its own')

    def test_the_names_over_the_neighbours_have_a_second_line(self):
        root = ET.parse(SKIN / 'xml/Home.xml').getroot()
        small = [c for c in root.iter('control') if c.get('type') == 'textbox' and (c.findtext('label') or '').startswith('$VAR[F5nn_')]
        tall = {c.findtext('label') for c in small if float(c.findtext('height')) >= 56}
        self.assertEqual(tall, {c.findtext('label') for c in small})
        for c in small:
            if float(c.findtext('height')) < 56:
                self.assertIn('povil.tab),continue', c.findtext('visible'), 'there the bar of how far lies under the first line')


    def size(self, font):
        text = (SKIN / 'xml/Font.xml').read_text(encoding='utf-8')
        return float(re.search(r'<name>%s</name>\s*<filename>[^<]+</filename>\s*<size>([\d.]+)<' % re.escape(font), text).group(1))


class EveryWord(Skin):
    """A text that is known beforehand has the room it needs: in Hebrew it is the beginning of a line that is too long that goes."""

    def setUp(self):
        try:
            from PIL import ImageFont
        except ImportError:
            self.skipTest('no Pillow here')
        self.fonts, self.truetype = {}, ImageFont.truetype
        for name, file, size in re.findall(r'<name>([^<]+)</name>\s*<filename>([^<]+)</filename>\s*<size>([\d.]+)</size>', (SKIN / 'xml/Font.xml').read_text(encoding='utf-8')):
            self.fonts.setdefault(name.strip(), (file.strip(), int(float(size))))
        self.roots = {path: ET.parse(path).getroot() for path in windows()}
        self.variables = {}
        for root in self.roots.values():
            for v in root.iter('variable'):
                self.variables.setdefault(v.get('name'), [x.text or '' for x in v.findall('value')])

    def texts(self, text, deep=0):
        text = text.strip()
        name = re.fullmatch(r'\$VAR\[([^\],]+)\]', text)
        if name and deep < 5:
            for value in self.variables.get(name.group(1), []):
                yield from self.texts(value, deep + 1)
        elif text and '$' not in text and not text.isdigit():
            yield re.sub(r'\[/?(?:B|I|COLOR[^\]]*)\]', '', text).replace('[CR]', '\n')

    def test_no_text_is_cut(self):
        number = lambda x: float(x) if re.fullmatch(r'-?[\d.]+', (x or '').strip()) else None
        ready, cut, seen = {}, [], 0
        for path, root in self.roots.items():
            for c in root.iter('control'):
                if c.get('type') not in ('label', 'button', 'togglebutton') or (c.findtext('scroll') or '').strip().lower() in ('true', 'yes'):
                    continue
                font, wide = self.fonts.get((c.findtext('font') or '').strip()), number(c.findtext('width'))
                unseen = (c.findtext('textcolor') or '').startswith('00') and (c.findtext('focusedcolor') or '00').startswith('00')
                if not font or not font[0].startswith('OnyxUI') or not wide or wide < 12 or unseen or 'false' in [v.text for v in c.findall('visible')]:
                    continue
                room = wide - (0 if c.get('type') == 'label' else 2 * (number(c.findtext('textoffsetx')) or 0))
                if (c.findtext('wrapmultiline') or '').strip().lower() in ('true', 'yes'):
                    room *= .94 * max(1, (number(c.findtext('height')) or 0) // (font[1] * 1.2))
                letters = ready.setdefault(font, None) or self.truetype(str(SKIN / 'fonts' / font[0]), font[1])
                ready[font] = letters
                for tag in ('label', 'label2', 'altlabel'):
                    for text in self.texts(c.findtext(tag) or ''):
                        seen += 1
                        need = max(letters.getlength(line) for line in text.split('\n'))
                        if need > room + 1:
                            cut.append((path.name, round(room), round(need), text))
        self.assertGreater(seen, 1000)
        self.assertEqual(cut, [])


class OneLook(Skin):
    """A button is a bar of onyx in a line of gold, and of gold where the eye is: in every window."""

    def test_no_button_was_left_in_the_look_before(self):
        old = [(path.name, c.get('id')) for path in windows() for c in ET.parse(path).getroot().iter('control')
               if c.get('type') in ('button', 'togglebutton', 'radiobutton') and ((c.findtext('texturefocus') or '').strip() == 'povil/living/chipf.png'
                                                                                    or (c.findtext('texturenofocus') or '').strip() in ('povil/deep/btn.png', 'povil/living/chip.png'))]
        self.assertEqual([x for x in old if x[0] not in ('LivingPick60.xml', 'LivingEnd60.xml', 'LivingWall60.xml')], [], 'those three belong to the looks before')


class ItRests(Skin):
    SCREENS = ('InfRest.xml', 'Custom_LivingGallery.xml', 'MusicVisualisation.xml')

    def test_nothing_moves_for_ever(self):
        """A minute and a half after the last key nothing on the screen has to be drawn any more. (What turns while something is waited for goes on: it is gone as soon as it is there.)"""
        rests = goes_on = 0
        for path in windows():
            if path.name in self.SCREENS or 'progress' in path.name:
                continue
            root = ET.parse(path).getroot()
            for c in root.iter('control'):
                for a in c.findall('animation'):
                    if 'true' not in (a.get('loop'), a.get('pulse')) and not any('true' in (e.get('loop'), e.get('pulse')) for e in a.findall('effect')):
                        continue
                    if 'System.IdleTime(' in (a.get('condition') or '') or any('System.IdleTime(' in v for v in above(root, c)):
                        rests += 1
                    else:
                        goes_on += 1
        self.assertGreater(rests, 400)
        self.assertLess(goes_on, rests / 3)

    def test_the_home_is_still_after_a_minute_and_a_half(self):
        for c in self.home.iter('control'):
            for a in c.findall('animation'):
                if a.get('loop') == 'true' or a.get('pulse') == 'true' or any(e.get('loop') == 'true' or e.get('pulse') == 'true' for e in a.findall('effect')):
                    when = (a.get('condition') or '') + ' + '.join(above(self.home, c))
                    self.assertRegex(when, r'System\.IdleTime\(|HasFocus\(|d\.wait|inf\.go|five\.fly|povil\.tr\.opening|studio\.wait|Container\(\d+\)\.IsUpdating|inf\.cover|inf\.all|IsLoading|870130|870098|871006',
                                     (c.get('type'), c.get('id'), c.get('description'), (c.findtext('texture') or '')[:60]))

    def test_a_story_that_rolls_comes_to_rest_too(self):
        for path in windows():
            if path.name == 'Custom_LivingGallery.xml':          # (the screen that is there only while nobody touches anything)
                continue
            for box in ET.parse(path).getroot().iter('autoscroll'):
                when = box.text or 'true'
                if float(box.get('time') or 0) and when != 'false' and 'Player.Has' not in when:
                    self.assertIn('!System.IdleTime(90)', when, path.name)


class UnderAWindowThatCoversAll(Skin):
    """A dialog does not stop Kodi from drawing what lies under it. The stage stops when somebody has covered it, and is there again in the frame in which they leave."""
    HOSTS = {'Home.xml': 1, 'DialogVideoInfo.xml': 1, 'View_POVIL.xml': 2, 'View_502_Panel.xml': 1}

    @staticmethod
    def file(window):
        if window == 'movieinformation':
            return XML / 'DialogVideoInfo.xml'
        if window.isdigit():
            return next(p for p in XML.glob('Custom_*.xml') if ET.parse(p).getroot().get('id') == window)
        return next(p for p in (SKIN / 'resources').rglob(window))

    def grounds(self, path):
        """The conditions of every picture over the whole screen through which nothing is seen."""
        root = flat(ET.parse(path).getroot())
        up = {c: p for p in root.iter() for c in p}
        for c in root.iter('control'):
            texture = c.find('texture')
            if c.get('type') != 'image' or texture is None or not re.search(r'povil/(white\.png|ambient\.jpg)$', texture.text or ''):
                continue
            tint = texture.get('colordiffuse') or c.findtext('colordiffuse') or 'FF'
            x, y, parent = 0, 0, c
            while parent is not None:
                x, y, parent = x + number(parent, 'left'), y + number(parent, 'top'), up.get(parent)
            if x <= 0 and y <= 0 and x + number(c, 'width') >= 1920 and y + number(c, 'height') >= 1080 and tint[:2].upper() == 'FF':
                # (871051: the page stops its own stage only under a window that covers the page, and so the home as well)
                yield ' + '.join(v for v in above(root, c) if v not in ('true', 'Control.IsVisible(871000)', 'Control.IsVisible(871051)'))

    def test_only_a_window_with_a_ground_of_its_own_hides_the_stage(self):
        for name, many in self.HOSTS.items():
            root = ET.parse(XML / name).getroot()
            stages = [c for c in root.iter('control') if c.get('description') == 'stage 5']
            self.assertEqual(len(stages), many, name)
            for stage in stages:
                asked = re.fullmatch(r'Control\.IsVisible\((8\d1051|876051|871051)\)', stage.findtext('visible') or '')
                self.assertTrue(asked, (name, stage.findtext('visible')))
                state = next(c for c in root.iter('control') if c.get('id') == asked[1])
                rule = state.findtext('visible')
                self.assertRegex(rule, r'^!\[.*\]$')
                them = re.findall(r'Window\.IsActive\(([^)]+)\)', rule)
                self.assertGreater(len(them), 25, name)
                self.assertEqual('movieinformation' in them, name != 'DialogVideoInfo.xml')
                for window in them:
                    grounds = list(self.grounds(self.file(window)))
                    turned = {g[2:-1] if g.startswith('![') and g.endswith(']') else '!' + g if not g.startswith('!') else g[1:] for g in grounds}
                    self.assertTrue('' in grounds or turned & set(grounds), (window, grounds))

    def test_it_goes_only_after_the_other_one_stands(self):
        """The new window fades in. For that long the state holds (an animation of its own that shows nothing)."""
        root = ET.parse(XML / 'Home.xml').getroot()
        state = next(c for c in root.iter('control') if c.get('id') == '871051')
        hold = max(int(e.get('time') or 0) + int(e.get('delay') or 0) for a in state.findall('animation') if (a.get('type') or (a.text or '').strip()) == 'Hidden' for e in ([a] if a.get('effect') else a.findall('effect')))
        self.assertGreaterEqual(hold, 500)
        self.assertLess(hold, 1500)

    def test_between_two_films_of_the_resting_screen_there_is_the_night(self):
        self.assertIn('', list(self.grounds(WINDOWS / 'InfRest.xml')))


class TheRoomOfTheChildren(Skin):
    def test_three_toys_three_lists_and_the_way_out(self):
        controls = flat(ET.parse(XML / 'Home.xml').getroot()).find('controls')
        room = next(c for c in controls if c.get('id') == '9880')
        self.assertEqual(room.findtext('visible'), CHILD)
        does = {c.get('id'): [e.text for e in c.findall('onclick')] for c in room.iter('control') if c.get('id') and c.findall('onclick')}
        for toy in ('9500', '9501', '9502'):
            self.assertTrue(any('ActivateWindow(' in d or 'AlarmClock(five_fly' in d for d in does[toy]), does[toy])
        self.assertLessEqual({'9503', '9504', '8415'}, set(does))

    def test_the_file_as_it_ships_is_the_one_the_wizard_would_write(self):
        """The Wizard looks after the children's room at every start. Were one byte different it would write the home anew, and the skin would load twice."""
        libs = ROOT / 'plugin.program.kodipovilwizard/resources/libs'
        spec = importlib.util.spec_from_file_location('child_profiles_for_five', libs / 'child_profiles.py')
        module = importlib.util.module_from_spec(spec)
        done = []
        fakes = {n: mock.MagicMock() for n in ('xbmc', 'xbmcgui', 'xbmcvfs', 'xbmcaddon')}
        fakes['xbmc'].executebuiltin = done.append
        fakes.update(kodi_command_for_tests.modules(fakes['xbmc']))
        with mock.patch.dict(sys.modules, fakes), mock.patch.object(sys, 'dont_write_bytecode', True), tempfile.TemporaryDirectory() as raw:
            spec.loader.exec_module(module)
            for name in ('xml/Home.xml', 'resources/ChildHome.xml'):
                (Path(raw) / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(SKIN / name, Path(raw) / name)
            before = (Path(raw) / 'xml/Home.xml').read_bytes()
            self.assertFalse(module.install_home(str(Path(raw) / 'xml/Home.xml')))
            self.assertEqual((Path(raw) / 'xml/Home.xml').read_bytes(), before)


class ThePlayer(Skin):
    ROWS = {'0': ('7867', '7868', '7869'), '1': ('7136', '7134', '7135'), '2': ('7167', '7165', '7166'), '3': ('7219', '7217', '7218'), '4': ('7260', '7258', '7259')}

    def test_the_three_buttons_of_the_evening_are_in_all_five(self):
        root = window(XML / 'VideoOSD.xml')
        there = {c.get('id'): c for c in root.iter('control') if c.get('type') == 'button'}
        for ids in self.ROWS.values():
            for i, does in zip(ids, ('RunScript(special://skin/scripts/more5.py,ask)', 'Skin.ToggleSetting(Night5)', 'RunScript(special://skin/scripts/stuck5.py)')):
                self.assertIn(does, [e.text for e in there[i].findall('onclick')], i)
                self.assertIn('Player.HasVideo', ' + '.join(above(root, there[i])))

    def test_no_row_is_wider_than_the_screen(self):
        """A row that is too long begins on the left and scrolls, whatever its side was."""
        root = window(XML / 'VideoOSD.xml')
        for row in root.iter('control'):
            if row.get('type') == 'grouplist' and row.get('id') in ('7006', '7102', '7141', '7182', '7241'):
                gap = number(row, 'itemgap')
                wide = [number(c, 'width') for c in row.findall('control') if c.get('type') in ('button', 'togglebutton', 'radiobutton')]
                shown = [w for w in wide if w]
                self.assertGreater(number(row, 'width') or 1920, 0)
                self.assertLessEqual(number(row, 'left') + min(sum(shown) + gap * (len(shown) - 1), number(row, 'width') or 1920), 1920, row.get('id'))


class ThePuzzle(unittest.TestCase):
    """The children's puzzle: whoever is in the picture steps out of it when it is whole."""
    @unittest.skipUnless(NEW, 'the skin here is older than Onyx 5')
    def setUp(self):
        self.told, self.at, self.ready = {}, [], True
        gui = types.SimpleNamespace(WindowXMLDialog=object, Window=lambda n: types.SimpleNamespace(getProperty=lambda k: '', setProperty=lambda *a: None, clearProperty=lambda k: None))
        fakes = {'xbmc': mock.MagicMock(), 'xbmcgui': gui, 'xbmcvfs': mock.MagicMock(), 'ask62': types.ModuleType('ask62')}
        for name in ('deep62', 'dive62', 'living60', 'five_about', 'memory51', 'engine43', 'catalog22', 'studio_core21'):
            fakes[name] = mock.MagicMock()
        spec = importlib.util.spec_from_file_location('inf62_for_five', SKIN / 'scripts/inf62.py')
        self.m = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, fakes), mock.patch.object(sys, 'dont_write_bytecode', True), mock.patch.object(sys, 'path', [str(SKIN / 'scripts')] + sys.path):
            spec.loader.exec_module(self.m)
        self.w = self.m.Puzzle.__new__(self.m.Puzzle)
        self.w.gone = False
        self.w.getProperty = lambda k: self.told.get(k, '')
        self.w.setProperty = lambda k, v: (self.told.__setitem__(k, v), self.at.append((k, v)))
        self.w.drawn = lambda d, s: self.ready
        self.w.wait = lambda s: True
        self.w.focus = lambda i, tries=40: self.at.append(('focus', i))

    def test_the_wall_falls_when_somebody_can_step_out(self):
        self.w.whole()
        self.assertEqual(self.at, [('fell', '1'), ('out', '1'), ('focus', 6461)])

    def test_when_nobody_can_the_picture_stays(self):
        self.ready = False
        self.w.whole()
        self.assertEqual(self.at, [('out', '1'), ('focus', 6461)])

    def test_the_window_was_closed_meanwhile(self):
        self.w.wait = lambda s: False
        self.w.whole()
        self.assertEqual(self.at, [])

    def test_the_window(self):
        root = flat(ET.parse(WINDOWS / 'InfPuzzle.xml').getroot())
        ids = {c.get('id') for c in root.iter('control')}
        self.assertLessEqual({str(n) for n in [*range(6400, 6412), 6450, 6451, 6452, 6455, 6460, 6461, 6462, *range(6470, 6482)]}, ids, 'what the script moves')
        wall = next(c for c in root.iter('control') if c.get('description') == 'the wall')
        self.assertEqual(wall.findtext('visible'), 'String.IsEmpty(Window.Property(fell))')
        self.assertLessEqual({str(n) for n in [*range(6400, 6412), 6450, 6451, 6452]}, {c.get('id') for c in wall.iter('control')}, 'the stones fall with it')


def number(control, tag):
    value = control.findtext(tag) or '0'
    return int(value) if re.match(r'-?\d+$', value) else 0


if __name__ == '__main__':
    unittest.main()
