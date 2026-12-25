"""Two requests of viewers (25 Dec 2026, Onyx 4.0.2), in all three looks.

The players led only to the choice of a subtitle: whoever watched a channel with subtitles of its own had to change to another
player to reach their settings. And the window that moves the subtitle lets the film be seen through it again: it covered a
third of the picture whose lips one looks at."""
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from onyx_looks import holds, opened

SKIN = Path(__file__).resolve().parents[1] / 'skin.povil.onyx'
LOOKS = ('living', 'onyx3', 'classic')
SETTINGS = 'ActivateWindow(OSDSubtitleSettings)'


def text(look, name):
    """A window of one of the looks: its own when it has one (an older look brings only what differs)."""
    own = opened(look) / 'xml' / name if look != 'living' else SKIN
    return (own if own.is_file() else SKIN / 'xml' / name).read_text(encoding='utf-8')


def players(look):
    home = text(look, 'Includes_POVIL_Home.xml')
    found = [ET.fromstring('<all>%s</all>' % home.split('<include name="StudioPlayer%d">' % n, 1)[1].split('</include>', 1)[0])
             for n in range(5)]
    return found, home


class TheButton(unittest.TestCase):
    def test_every_player_leads_to_the_settings_of_the_subtitles(self):
        for look in LOOKS:
            found, home = players(look)
            for n, player in enumerate(found):
                where = (look, 'player %d' % n)
                buttons = [c for c in player.iter('control') if [e.text for e in c.findall('onclick')] == [SETTINGS]]
                self.assertEqual(1, len(buttons), where)
                button = buttons[0]
                # its name stands on it, or under the row for as long as it is the chosen one
                named = '<value condition="Control.HasFocus(%s)">הגדרות כתוביות</value>' % button.get('id')
                self.assertTrue(button.findtext('label') == 'הגדרות כתוביות' or named in home, where)
                for live in ((), ('VideoPlayer.Content(LiveTV)',)):
                    self.assertTrue(holds(button.findtext('visible'), ('VideoPlayer.HasSubtitles',) + live), (where, live))
                self.assertFalse(holds(button.findtext('visible'), ('VideoPlayer.Content(LiveTV)',)), where)
                ids = [c.get('id') for c in player.iter('control') if c.get('id')]
                self.assertEqual(1, ids.count(button.get('id')), where)
                for picture in ('texturefocus', 'texturenofocus'):
                    name = button.findtext(picture) or ''
                    if name.startswith('povil/'):
                        self.assertTrue((SKIN / 'media' / name).is_file(), (where, name))

    def test_a_remote_gets_to_it(self):
        for look in LOOKS:
            found, home = players(look)
            for n, player in enumerate(found):
                parents = {child: parent for parent in player.iter() for child in parent}
                button = next(c for c in player.iter('control') if [e.text for e in c.findall('onclick')] == [SETTINGS])
                place = parents[button]
                where = (look, 'player %d' % n, button.get('id'))
                # inside a list of buttons Kodi leads from one to the next by itself; outside one somebody has to lead here
                if place.get('type') != 'grouplist':
                    leads = [e for c in player.iter('control') if c is not button for e in c
                             if e.tag in ('onleft', 'onright', 'onup', 'ondown') and e.text == button.get('id')]
                    self.assertTrue(leads, where)
                buttons = [c for c in place.findall('control') if c.get('type') in ('button', 'togglebutton')]
                self.assertGreater(len(buttons), 1, where)

    def test_the_onyx_player_says_its_name_and_the_sides_lead_to_it(self):
        for look in LOOKS:
            onyx = players(look)[0][0]
            left = next(c for c in onyx.iter('control') if c.get('id') == '7006')
            self.assertEqual(['7012', '7028'], [c.get('id') for c in left if c.tag == 'control' and c.get('type') == 'button'][-2:], look)
            leads = [(e.get('condition'), e.text) for c in onyx.iter('control') for e in c if e.tag in ('onleft', 'onright')]
            for k, (condition, target) in enumerate(leads):
                if target == '7012' and condition in (None, 'Control.IsVisible(7012)'):
                    # (it goes away with the subtitles: only while it is there does anything lead to it, and before its neighbour)
                    self.assertEqual(('Control.IsVisible(7028)', '7028'), leads[k - 1], look)
            self.assertIn('<value condition="Control.HasFocus(7028)">הגדרות כתוביות</value>', players(look)[1], look)


    def test_a_row_of_words_has_room_for_all_of_them(self):
        # Seen on the screen: with an eighth button the last word of the row was cut at its end.
        try:
            from PIL import ImageFont
        except ImportError:
            self.skipTest('Pillow is not here')
        fonts = (SKIN / 'xml/Font.xml').read_text(encoding='utf-8')
        name, size = re.search(r'<name>povil_meta_bold</name>\s*<filename>(.+?)</filename>\s*<size>(\d+)</size>', fonts).groups()
        font = ImageFont.truetype(str(SKIN / 'fonts' / name), int(size))
        for look in LOOKS:
            found, home = players(look)
            row = next(c for player in found for c in player.iter('control') if c.get('id') == '7241')
            buttons = [c for c in row if c.tag == 'control']
            self.assertEqual(8, len(buttons), look)
            wide = int(row.findtext('itemgap')) * (len(buttons) - 1)
            for button in buttons:
                said = button.findtext('label')
                variable = re.fullmatch(r'\$VAR\[(\w+)\]', said)
                words = re.findall(r'<value[^>]*>(.*?)</value>', home.split('<variable name="%s">' % variable[1], 1)[1]
                                   .split('</variable>', 1)[0]) if variable else [said]
                self.assertEqual(('auto', 'povil_meta_bold'), (button.findtext('width'), button.findtext('font')))
                wide += max(font.getlength(word) for word in words) + 2 * int(button.findtext('textoffsetx'))
            self.assertLessEqual(wide, int(row.findtext('width')) - 20, look)

    def test_a_row_of_pictures_has_room_for_all_of_them(self):
        # ... and for the last one when it is chosen: it grows by an eighth.
        for look in LOOKS:
            found, _home = players(look)
            for player, top in ((1, 1), (2, 1)):
                rows = [c for c in found[player].iter('control') if c.get('type') == 'grouplist'
                        and c.findtext('orientation') == 'horizontal' and any(
                            (b.findtext('texturefocus') or '').startswith('povil/osd/') for b in c.findall('control'))]
                self.assertGreaterEqual(len(rows), top, (look, player))
                for row in rows:
                    buttons = [int(c.findtext('width')) for c in row.findall('control') if c.findtext('width', '').isdigit()]
                    wide = sum(buttons) + int(row.findtext('itemgap')) * (len(buttons) - 1)
                    self.assertLessEqual(wide + .06 * buttons[-1], int(row.findtext('width')), (look, player, row.get('id')))

    def test_a_frame_around_the_buttons_goes_around_all_of_them(self):
        framed = 0
        for look in LOOKS:
            onyx = players(look)[0][0]
            row = next(c for c in onyx.iter('control') if c.get('id') == '7006')
            buttons = [c for c in row if c.tag == 'control' and c.get('type') == 'button']
            frames = [c for c in onyx.iter('control') if c.get('type') == 'image' and c.findtext('left') == row.findtext('left')
                      and (c.findtext('texture') or '').endswith('wing17.png')]
            framed += bool(frames)
            for there in ((), ('7027',), ('7028',), ('7027', '7028')):
                shown = [c for c in buttons if c.get('id') not in ('7027', '7028') or c.get('id') in there]
                long = sum(int(c.findtext('width')) for c in shown) + int(row.findtext('itemgap')) * (len(shown) - 1)
                self.assertLessEqual(long, int(row.findtext('width')), (look, there))
                if frames:
                    seen = [int(c.findtext('width')) for c in frames
                            if holds(c.findtext('visible'), tuple('Control.IsVisible(%s)' % i for i in there))]
                    self.assertEqual([long + 56], seen, (look, there))
        self.assertEqual(1, framed)                  # (the oldest look has it)


class TheWindowThatMovesTheSubtitle(unittest.TestCase):
    def test_the_film_is_seen_through_it(self):
        colours = (SKIN / 'colors/defaults.xml').read_text(encoding='utf-8')
        alpha = {name: int(value, 16) for name, value in re.findall(r'<color name="(OSD\w+)">(\w\w)\w{6}</color>', colours)}
        variables = (SKIN / 'xml/Includes_Variables.xml').read_text(encoding='utf-8')
        usual = re.findall(r'<value>(\w+)</value>', variables.split('<variable name="OSDTransperancy">', 1)[1].split('</variable>', 1)[0])
        self.assertEqual(1, len(usual))
        self.assertTrue(0x60 <= alpha[usual[0]] <= 0xE0, alpha)
        for look in LOOKS:
            window = ET.fromstring(text(look, 'Custom_POVILSync.xml'))
            panel = next(c for c in window.iter('control') if c.get('type') == 'image').find('texture')
            # (the skin's own setting for the windows over a film)
            self.assertEqual('$VAR[OSDTransperancy]', panel.get('colordiffuse'), look)
            for button in [c for c in window.iter('control') if c.get('type') == 'button']:
                rest = button.find('texturenofocus').get('colordiffuse')
                if rest and re.fullmatch(r'\w{8}', rest):
                    self.assertLess(int(rest[:2], 16), 0xC0, (look, button.get('id')))


if __name__ == '__main__':
    unittest.main()
