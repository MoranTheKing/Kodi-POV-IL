"""Onyx 5: where the arrows lead on the home, and how one sees where one stands.

A viewer wrote on 26 December 2026: "It is not clear with the arrows. One stands on the tabs at the top; Down should bring you to
the main row of that tab, and that is not what happens. Every screen is full of buttons. It is critical to know where you stand."
Since 5.0.1 the way is: the tab, its main row, the buttons, the second row and so on, and the same way back up."""
import re
import unittest
import xml.etree.ElementTree as ET

from onyx5_arrows import ROWS, XML, Home, Skin
from test_onyx5_live import ORDERS, settings

PHONE = 'String.IsEqual(Skin.String(Wide5),b)'


def filled(rows):
    """Which of the rows have something in them."""
    rows = list(rows)
    return [rows, rows[:1], rows[1:], rows[-1:], rows[::2], rows[1::2]]


class Arrows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skin = Skin()

    def homes(self, *extra):
        """(the rows with something in them, the home as it is when the eye is on that tab)"""
        for tab, rows in ROWS.items():
            for full in filled(rows):
                if full:
                    yield tab, full, Home(self.skin, tab, full, extra)

    def go(self, home, key, much):
        way = [home.where()]
        for _ in range(much):
            home.press(key)
            way.append(home.where())
        return way

    def test_from_a_tab_to_its_main_row_to_the_buttons_to_the_next_row_and_back_up(self):
        for tab, full, home in self.homes():
            if tab == 'hub':                                # (a room of a streaming service has no tab of its own: one comes in on a row)
                home.place(str(full[0]))
                way = [full[0], 'buttons', *full[1:]]
            else:
                way = ['tab', full[0], 'buttons', *full[1:]]
            with self.subTest(tab, full=full):
                down = self.go(home, 'Down', len(way) + 1)
                self.assertEqual(down, way + way[-1:] * 2)  # (at the end the eye stays where it is)
                self.assertEqual(self.go(home, 'Up', len(way) - 1), way[::-1])

    def test_back_leads_from_everywhere_to_the_tab(self):
        for tab, full, home in self.homes():
            for much in range(1, len(full) + 2):
                home = Home(self.skin, tab, full)
                if tab == 'hub':
                    home.place(str(full[0]))
                self.go(home, 'Down', much)
                self.assertNotEqual(home.where(), 'tab')
                home.press('Back')
                self.assertEqual(home.where(), 'tab', (tab, full, much))

    def test_whoever_stands_there_belongs_to_the_place_of_the_eye(self):
        for tab, full, home in self.homes():
            for key, much in (('', 1), ('Down', len(full) + 1), ('Up', len(full) + 1), ('Down', 3), ('Back', 1)):
                for _ in range(much):
                    if key and not (tab == 'hub' and key != 'Down'):
                        home.press(key)
                    if home.where() in ('tab', 'buttons'):
                        self.assertEqual(home.shown(), str(full[0]), (tab, full, key))
                    else:
                        self.assertEqual(home.shown(), str(home.where()), (tab, full, key))

    def test_the_last_line_says_what_down_brings(self):
        for tab, full, home in self.homes():
            if tab == 'hub':
                continue
            for _ in range(len(full) + 1):
                here, said = home.where(), home.text('$VAR[F5down]')
                if here == full[0]:
                    self.assertEqual(said, 'עוד אפשרויות')
                elif here == 'tab':
                    self.assertEqual(said, home.text('$VAR[LvTitle]'), (tab, full))
                else:
                    self.assertEqual(said, home.text('$VAR[LvNextTitle]'), (tab, full, here))
                home.press('Down')

    def test_where_nothing_is_there_the_buttons_are(self):
        for tab in ROWS:
            home = Home(self.skin, tab, (), empty=True)
            if tab != 'hub':
                self.assertTrue(home.seen('871029'), tab)   # they are to be seen at once
                home.press('Down')
                self.assertEqual(home.where(), 'buttons', tab)
                home.press('Down')
                self.assertEqual(home.where(), 'buttons', tab)
                home.press('Up')
                self.assertEqual(home.where(), 'tab', tab)

    def test_the_buttons_are_only_there_when_the_eye_is_on_them(self):
        for tab, full, home in self.homes():
            home.place(str(full[0]))
            for _ in range(len(full) + 2):
                self.assertEqual(home.seen('871029'), home.where() == 'buttons', (tab, full))
                home.press('Down')

    def test_on_a_wide_phone_the_buttons_stay_under_the_finger_and_nothing_leads_through_them(self):
        for tab, full, home in self.homes(PHONE):
            if tab == 'hub':
                home.place(str(full[0]))
                way = list(full)
            else:
                way = ['tab', *full]
                self.assertTrue(home.seen('871029'), tab)
            self.assertEqual(self.go(home, 'Down', len(way) - 1), way, tab)
            self.assertEqual(self.go(home, 'Up', len(way) - 1), way[::-1], tab)

    def test_the_live_tab_in_an_order_of_ones_own(self):
        rows = list(ROWS['live'])
        for order in ORDERS:
            shown = [rows[i] for i in ((0, 1, 2) if order is None else order)]
            for full in (shown, shown[1:], shown[:1]):
                if not full:
                    continue
                home = Home(self.skin, 'live', full, settings(order))
                self.assertEqual(self.go(home, 'Down', len(full) + 1), ['tab', full[0], 'buttons', *full[1:]], (order, full))
                self.assertEqual(self.go(home, 'Up', len(full) + 1), ['tab', full[0], 'buttons', *full[1:]][::-1], (order, full))


class OneLight(unittest.TestCase):
    """Gold is where the eye is."""

    @classmethod
    def setUpClass(cls):
        cls.skin = Skin()

    def test_a_tab_is_gold_only_under_the_eye(self):
        self.assertEqual(len(self.skin.tabs), 11)
        for name, tab in self.skin.tabs.items():
            self.assertEqual(tab.findtext('alttexturefocus'), 'povil/five/keyf.png', name)
            self.assertNotIn('keyf', tab.findtext('alttexturenofocus'), name)
            self.assertTrue(tab.findtext('focusedcolor').startswith('FF1A'), name)          # dark letters on gold

    def test_a_button_is_gold_only_under_the_eye(self):
        buttons = [c for c in self.skin.controls['9100'].iter('control') if c.get('type') == 'button']
        self.assertGreater(len(buttons), 150)
        for c in buttons:
            rest = c.find('texturenofocus')
            self.assertNotRegex(rest.text or '', r'key[fw]\.png', c.get('id'))
            self.assertNotEqual(c.findtext('textcolor'), 'FF14110D', c.get('id'))

    def test_the_way_into_the_cinema_is_a_hint_and_not_a_place(self):
        found = [c for c in self.skin.root.iter('control') if c.get('description') == 'Cinema entry']
        self.assertEqual(len(found), 2)
        for c in found:
            self.assertNotIn('keyf', ''.join(t.text or '' for t in c.iter('texture')))

    def test_a_line_of_light_lies_under_whoever_has_the_eye(self):
        light = [c for c in self.skin.root.iter('control') if c.get('description') in ('the eye is here', 'left and right')]
        self.assertEqual([c.findtext('visible') for c in light], ['Control.IsVisible(871079)'] * 2)
        for tab, rows in ROWS.items():
            home = Home(self.skin, tab, rows)
            home.place(str(rows[0]))
            for _ in range(4):
                self.assertEqual(home.seen('871079'), isinstance(home.where(), int), (tab, home.where()))
                home.press('Down')

    def test_a_running_trailer_does_not_darken_what_the_eye_is_on(self):
        for i in ('9000', '9100'):
            dark = [a.get('condition') for a in self.skin.controls[i].findall('animation') if 'povil.tr.on' in (a.get('condition') or '')]
            self.assertEqual(len(dark), 1)
            self.assertTrue(dark[0].endswith(' + !ControlGroup(%s).HasFocus' % i))


class BackDuringATrailer(unittest.TestCase):
    """Kodi opens the player when Back is pressed while something plays; a timer brings the home back and does what Back would have done."""

    def test_from_a_row_and_from_the_buttons_it_leads_to_the_tab(self):
        timers = {t.findtext('name'): t for t in ET.parse(XML / 'Timers.xml').getroot().iter('timer')}
        head = timers['living_head']
        self.assertNotIn('9100', head.findtext('start') + head.findtext('stop'))
        back = [k for k in timers['povil_trailer_a_back'].findall('onstart') if k.text == 'SetFocus($VAR[F5tab])']
        self.assertEqual(len(back), 1)
        self.assertIn('!Skin.TimerIsRunning(living_head)', back[0].get('condition'))
        self.assertFalse([k.text for t in timers.values() for k in t if re.search(r'SetFocus\(9100\)', k.text or '')])


if __name__ == '__main__':
    unittest.main()
