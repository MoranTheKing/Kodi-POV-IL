"""Onyx 5: where the arrows lead on the home, and how one sees where one stands.

A viewer wrote on 26 December 2026: "It is not clear with the arrows. One stands on the tabs at the top; Down should bring you to
the main row of that tab, and that is not what happens. Every screen is full of buttons. It is critical to know where you stand."
Since 5.0.1 the way is: the tab, its main row, the buttons, the second row and so on, and the same way back up.
A room of a streaming service has no tab, its buttons are its head: the buttons, the first row, the second row and so on."""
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
            way = ['buttons', *full] if tab == 'hub' else ['tab', full[0], 'buttons', *full[1:]]
            with self.subTest(tab, full=full):
                down = self.go(home, 'Down', len(way) + 1)
                self.assertEqual(down, way + way[-1:] * 2)  # (at the end the eye stays where it is)
                self.assertEqual(self.go(home, 'Up', len(way) - 1), way[::-1])

    def test_back_leads_from_everywhere_to_the_tab(self):
        for tab, full, home in self.homes():
            for much in range(1, len(full) + 2):
                home = Home(self.skin, tab, full)
                self.go(home, 'Down', much)
                self.assertNotEqual(home.where(), 'tab')
                home.press('Back')
                self.assertEqual(home.where(), 'tab', (tab, full, much))

    def test_whoever_stands_there_belongs_to_the_place_of_the_eye(self):
        for tab, full, home in self.homes():
            for key, much in (('', 1), ('Down', len(full) + 1), ('Up', len(full) + 1), ('Down', 3), ('Back', 1)):
                for _ in range(much):
                    if key and not (tab == 'hub' and (key == 'Back' or key == 'Up' and home.where() == 'buttons')):          # (that leaves the room)
                        home.press(key)
                    if home.where() in ('tab', 'buttons'):
                        self.assertEqual(home.shown(), str(full[0]), (tab, full, key))
                    else:
                        self.assertEqual(home.shown(), str(home.where()), (tab, full, key))

    def test_the_last_line_says_what_down_brings(self):
        for tab, full, home in self.homes():
            for _ in range(len(full) + 1):
                here, said = home.where(), home.text('$VAR[F5down]')
                if here == full[0] and tab != 'hub':
                    self.assertEqual(said, 'עוד אפשרויות')
                elif here == ('buttons' if tab == 'hub' else 'tab'):
                    self.assertEqual(said, home.text('$VAR[LvTitle]'), (tab, full))
                else:
                    self.assertEqual(said, home.text('$VAR[LvNextTitle]'), (tab, full, here))
                home.press('Down')

    def test_where_nothing_is_there_the_buttons_are(self):
        for tab in ROWS:
            home = Home(self.skin, tab, (), empty=True)
            if tab == 'hub':
                home.place('9211')                          # (another service: the eye stays there until something comes)
                self.assertTrue(home.seen('871029'))
                home.press('Down')
                self.assertEqual(home.eye, '9211')
            else:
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
            way = ['buttons' if tab == 'hub' else 'tab', *full]
            self.assertTrue(home.seen('871029'), tab)
            self.assertEqual(self.go(home, 'Down', len(way) - 1), way, tab)
            self.assertEqual(self.go(home, 'Up', len(way) - 1), way[::-1], tab)

    def test_a_room_of_a_streaming_service_as_one_comes_in(self):
        # (at first the new way led from its buttons to the second row, and nowhere as long as only the first one had come)
        rows = list(ROWS['hub'])
        for kind, button in (('all', '9208'), ('movie', '9209'), ('tv', '9210')):
            for full in (rows[:1], rows[:3], rows, rows[1:]):
                home = Home(self.skin, 'hub', full)
                home.enter(kind)
                self.assertEqual((home.eye, home.text('$VAR[F5down]')), (button, home.text('$VAR[LvTitle]')))
                self.assertEqual(self.go(home, 'Down', len(full)), ['buttons', *full], kind)
                self.go(home, 'Up', len(full))
                self.assertEqual(home.eye, button, (kind, full))    # the button of what is open
                self.assertEqual(self.go(home, 'Up', 1)[-1], 'tab')
        # and from the button of another service, too
        home = Home(self.skin, 'hub', rows[:1])
        home.place('9212')
        self.assertEqual(self.go(home, 'Down', 2), ['buttons', rows[0], rows[0]])

    def test_an_empty_tab_shows_that_it_has_buttons(self):
        for tab in ('continue', 'favourites'):
            home = Home(self.skin, tab, ())
            self.assertTrue(home.seen('871029'), tab)
            home.press('Down')
            self.assertEqual(home.where(), 'buttons', tab)
            home = Home(self.skin, tab, list(ROWS[tab])[:1])
            self.assertFalse(home.seen('871029'), tab)

    def test_favourites_whose_buttons_were_all_hidden(self):
        hidden = ['Skin.HasSetting(POVILHideChip_favourites_%d)' % k for k in range(9)]
        own = ['String.IsEmpty(Skin.String(POVILChip_favourites_%d_%s))' % (k, what) for k in range(1, 7) for what in ('path', 'cmd')]
        for full in filled(ROWS['favourites']):
            home = Home(self.skin, 'favourites', full, hidden + own)
            self.assertNotEqual(home.text('$VAR[F5down]') if len(full) > 1 else 'x', 'עוד אפשרויות')
            self.assertEqual(self.go(home, 'Down', len(full) + 1), ['tab', *full, full[-1]], full)
            self.assertEqual(self.go(home, 'Up', len(full)), ['tab', *full][::-1], full)
            home = Home(self.skin, 'favourites', full, hidden[1:] + own)
            self.assertEqual(self.go(home, 'Down', 2), ['tab', full[0], 'buttons'], full)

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


class TheFirstRowIsEmpty(unittest.TestCase):
    """The lower rows are asked for when the eye leaves the tabs. Where the first one has nothing, Down leads to the buttons, and the
    rows would come in above the eye: "saved films" would be passed over. So then they are asked for at once."""

    def test_the_others_do_not_wait_for_somebody_to_go_down(self):
        skin = Skin()
        timers = {t.findtext('name'): t for t in ET.parse(XML / 'Timers.xml').getroot().iter('timer')}
        for tab, asked in (('favourites', 'povil.tab.favourites'), ('continue', 'povil.tab.continue'), ('israeli', 'povil.retry.5031'), ('kids', 'povil.retry.5051')):
            timer = timers['povil_deep_' + tab]
            self.assertEqual([k.text for k in timer.findall('onstart')], ['SetProperty(povil.deep.%s,1,home)' % tab])
            start = timer.findtext('start')
            for full, said, loading, eye, wanted in (((), True, False, None, True), ((), False, False, None, False), ((), True, True, None, False),
                                                     (ROWS[tab][:1], True, False, None, False), (ROWS[tab][:1], False, False, ROWS[tab][0], True)):
                home = Home(skin, tab, full, ['Window.IsActive(home)'] + ['Container(%d).IsUpdating' % ROWS[tab][0]] * loading)
                if eye:
                    home.place(str(eye))
                home.props.update({asked: '1' if said else '', 'povil.deep.' + tab: ''})
                self.assertEqual(home.true(start), wanted, (tab, len(full), said, loading, eye))
                home.props['povil.deep.' + tab] = '1'
                self.assertFalse(home.true(start), 'once only')
        # films and series: the build's own top ten has no address in the first seconds of a start, and counts as empty then
        for tab, first in (('movies', 5011), ('tv', 5021)):
            home = Home(skin, tab, (), ['Window.IsActive(home)'])
            home.props.update({'povil.retry.%d' % first: '1', 'povil.deep.' + tab: ''})
            self.assertFalse(home.true(timers['povil_deep_' + tab].findtext('start')), tab)


class AKeyWhileATrailerOpens(unittest.TestCase):
    """Kodi lays its busy window over the home while a player opens: 0.1 to 0.5 s on a strong computer, 1.3 s with one processor. Every
    key that was pressed then was lost (seen in a real Kodi, 26 December 2026: 12 of 12)."""

    def test_it_is_handed_on_to_the_screen_below(self):
        window = ET.parse(XML / 'DialogBusy.xml').getroot()
        own = window.find('defaultcontrol')
        button = next(c for c in window.iter('control') if c.get('id') == own.text)
        self.assertEqual((own.get('always'), button.get('type'), button.find('visible'), button.find('enable')), ('true', 'button', None, None))
        self.assertLess(int(button.findtext('left')) + int(button.findtext('width')), 0, 'nobody sees it, and no finger finds it')
        for key in ('Up', 'Down', 'Left', 'Right', 'Back'):
            does = button.findall('on' + key.lower())
            # first the window goes: SetFocus() and the labels of the home speak to whatever lies on top
            self.assertEqual([d.text for d in does], ['Dialog.Close(busydialog,true)', 'Dialog.Close(busydialognocancel,true)', 'Action(%s)' % key])
            self.assertEqual({d.get('condition') for d in does}, {'!String.IsEmpty(Window(home).Property(povil.tr.opening))'}, 'a list that loads keeps its keys: Back gives it up')
        self.assertFalse(button.findall('onclick'), 'OK could start a player while the other one is still opening')

    def test_for_the_home_it_is_nobody(self):
        """After a finger nobody has the focus, and the rows and texts go by the row that had it last. The busy window comes up a moment
        later, over everything that loads: with the focus of its button the home told of another film under the name (seen in a real Kodi)."""
        button = ET.parse(XML / 'DialogBusy.xml').getroot().findtext('defaultcontrol')
        nobody = '[String.IsEmpty(System.CurrentControlId) | String.IsEqual(System.CurrentControlId,%s)]' % button
        for name in ('Home.xml', 'Includes_POVIL_Home.xml'):
            text = (XML / name).read_text(encoding='utf-8')
            self.assertTrue(text.count(nobody), name)
            self.assertNotIn('String.IsEmpty(System.CurrentControlId', text.replace(nobody, ''), name)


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
