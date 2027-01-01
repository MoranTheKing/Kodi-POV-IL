"""Onyx 5 on a phone: a screen that is wider than sixteen to nine.

Kodi lays the skin's 1920 x 1080 over whatever screen there is, so on a phone every face became a quarter wider. Each window stands in
one group that is drawn narrower there, and whatever fills the whole width goes on to the edges. five5.py says when: Skin.String(Wide5)."""
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / 'skin.povil.onyx'
WIDE = 'String.IsEqual(Skin.String(Wide5),b)'
SMALLER = 81.0
# What is no window with a picture of its own: the pointer, and the quiet one that only holds the questions of the home.
PLAIN = ('Pointer.xml', 'Custom_LivingSafe.xml')


def windows():
    for path in [*sorted((SKIN / 'xml').glob('*.xml')), *sorted((SKIN / 'resources').rglob('*.xml'))]:
        root = ET.parse(path).getroot()
        if root.tag == 'window' and root.find('controls') is not None and len(root.find('controls')) and path.name not in PLAIN:
            yield path, root


def number(control, *tags):
    for tag in tags:
        try:
            return float(control.findtext(tag))
        except (TypeError, ValueError):
            pass
    return 0.


def zooms(control):
    """The movements of this control that are there on a wide screen alone, in the order in which they are written."""
    return [a for a in control.findall('animation') if a.get('condition') == WIDE and a.get('effect') == 'zoom']


@unittest.skipUnless((SKIN / 'scripts/five5.py').exists(), 'the skin here is older than Onyx 5')
class Wide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.all = list(windows())

    def test_every_window_stands_in_one_group_that_gets_narrower(self):
        self.assertGreater(len(self.all), 90)
        for path, root in self.all:
            controls = root.find('controls')
            # (on the home the Wizard looks for these two by their numbers; ChildHome.xml is where it takes the room of the children from)
            known = {'Home.xml': ('9879', '9880'), 'ChildHome.xml': ('9880',)}.get(path.name, ('878999',))
            groups = [c for c in controls if c.get('id') in known]
            self.assertEqual(len(groups), len(known), path.name)
            outside = [c for c in controls if c not in groups and c.tag == 'control']
            self.assertEqual(outside, [], path.name)
            for group in groups:
                mine = zooms(group)
                self.assertEqual(len(mine), 1, path.name)
                self.assertEqual(mine[0].get('end'), '%.2f,100' % SMALLER, path.name)
                self.assertEqual(mine[0].get('time', '0'), '0', path.name)

    def test_what_fills_the_width_goes_on_to_the_edges(self):
        """Its own movement for a wide screen stands first: Kodi does the first one last, after whatever else moves it."""
        seen = 0
        for path, root in self.all:
            for c in root.iter('control'):
                for z in zooms(c):
                    if c.get('id') in ('878999', '9879', '9880'):
                        continue
                    grows = float(z.get('end').split(',')[0])
                    self.assertGreater(grows, 100, (path.name, c.findtext('texture')))
                    self.assertIs(c.find('animation'), z, (path.name, c.findtext('texture')))
                    seen += 1
        self.assertGreater(seen, 800)

    def test_of_two_that_stand_for_each_other_only_one_is_seen(self):
        """A picture that keeps its proportions has a twin for the wide screen. Both at once would be drawn over each other, none at all would be a hole."""
        pairs = 0
        for path, root in self.all:
            for parent in root.iter():
                children = [c for c in parent if c.tag == 'control']
                for a, b in zip(children, children[1:]):
                    mine = [v.text for v in a.findall('visible')]
                    if '!' + WIDE in mine:
                        self.assertIn(WIDE, [v.text for v in b.findall('visible')], (path.name, a.findtext('texture')))
                        self.assertIsNone(b.get('id'), path.name)
                        pairs += 1
        self.assertGreater(pairs, 100)

    def test_nobody_is_there_twice(self):
        """The crowd goes on to both sides. A piece of it that stood on another one would be drawn darker."""
        for path, root in self.all:
            for parent in root.iter():
                places = {}
                for c in parent:
                    if c.tag == 'control' and re.search(r'five/crowdm?\d', c.findtext('texture') or ''):
                        key = (c.findtext('texture'), c.findtext('left') or c.findtext('posx'), c.findtext('top') or c.findtext('posy'), c.findtext('width'), tuple(v.text for v in c.findall('visible')))
                        self.assertNotIn(key, places, path.name)
                        places[key] = c

    def test_a_small_film_goes_with_its_window(self):
        """Kodi draws a film into the frame its group gives it, and keeps the film's own proportions there. A second one would be drawn twice."""
        small = 0
        for path, root in self.all:
            for c in root.iter('control'):
                if c.get('type') == 'videowindow' and 0 < number(c, 'width') < 1900:
                    self.assertFalse([v.text for v in c.findall('visible') if WIDE in (v.text or '')], path.name)
                    small += 1
        self.assertGreater(small, 0)

    def test_the_trailer_is_as_wide_as_the_sky(self):
        skies, filled = 0, 'String.IsEmpty(Window(home).Property(povil.tr.fill))'
        lists = [(p, ET.parse(p).getroot()) for p in sorted((SKIN / 'xml').glob('View_*.xml'))]          # (what a list shows is no window of its own)
        for path, root in [*self.all, *lists]:
            for parent in root.iter():
                row = [c for c in parent if c.tag == 'control' and c.get('type') == 'videowindow']
                said = [[v.text for v in c.findall('visible')] for c in row]
                for n, c in enumerate(row):
                    if WIDE not in said[n] or filled not in said[n]:
                        continue
                    usual, whole = row[n - 1], row[n + 1]
                    self.assertIn('!' + WIDE, said[n - 1], path.name)
                    self.assertTrue({WIDE, '!' + filled} <= set(said[n + 1]), path.name + ': one of the two stands there, never both')
                    for one in (c, whole):
                        self.assertIsNone(one.get('id'), path.name)
                        self.assertEqual(len(zooms(one)), 1, path.name)
                    # as wide as the world, and as high as its width asks for, with the horizon in the same place
                    self.assertAlmostEqual(number(c, 'height') * SMALLER / 100, 1080 * 1.0125, delta=1, msg=path.name)
                    # Kodi itself zooms it (trailers.py fills()): as high as the screen, so a subtitle stands where it does in a film
                    self.assertEqual([number(whole, k) for k in ('top', 'width', 'height')], [number(usual, k) for k in ('top', 'width', 'height')], path.name)
                    moves = [e for a in whole.findall('animation') if a not in zooms(whole) for e in (a.findall('effect') or [a])]
                    self.assertEqual({(e.get('effect') or e.get('type'), e.get('end')) for e in moves}, {('slide', '0,190')}, path.name + ': it stays as wide')
                    self.assertEqual(number(whole, 'top') + 190, 0)
                    skies += 1
        self.assertGreaterEqual(skies, 4)          # the home, the page, two kinds of lists

    def test_a_strip_that_goes_on_ends_softly(self):
        ends = 0
        for path, root in self.all:
            for c in root.iter('control'):
                if (c.findtext('texture') or '').endswith('five/ends.png'):
                    rules = ' + '.join(v.text or '' for v in c.findall('visible'))
                    self.assertIn(WIDE, rules, path.name)
                    self.assertRegex(rules, r'Container\(\d+\)\.Has(Next|Previous)', path.name)
                    ends += 1
        self.assertGreater(ends, 1)
        self.assertTrue((SKIN / 'media/povil/five/ends.png').is_file())

    def test_the_script_measures_the_screen_and_takes_it_back(self):
        source = (SKIN / 'scripts/five5.py').read_text(encoding='utf-8')
        self.assertIn('getScreenWidth', source)
        self.assertIn("'Skin.SetString(Wide5,%s)' % w if w else 'Skin.Reset(Wide5)'", source)


if __name__ == '__main__':
    unittest.main()
