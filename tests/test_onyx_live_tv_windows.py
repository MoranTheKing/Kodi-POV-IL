"""The viewer's own channels in Kodi's own windows (the channels, the guide, one programme, the two lists over the picture) in the look
of the stage. Kodi fills these windows by the numbers of their controls, so every one of those numbers has to be there; what is
said beside the golden television comes straight from Kodi's guide; and a long Hebrew name keeps its beginning.
"""
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from onyx_looks import of_the_look_before, opened

SKIN = Path(__file__).resolve().parents[1] / 'skin.povil.onyx'
XML = SKIN / 'xml'
CHANNELS, GUIDE, ABOUT, OVER, TODAY = WINDOWS = ('MyPVRChannels.xml', 'MyPVRGuide.xml', 'DialogPVRInfo.xml', 'DialogPVRChannelsOSD.xml', 'DialogPVRChannelGuide.xml')
LAYOUTS = ('itemlayout', 'focusedlayout', 'channellayout', 'focusedchannellayout')
OVER_NOW = 'Integer.IsGreater(ListItem.Progress,99)'


def window(name, folder=XML):
    return ET.parse(folder / name).getroot()


def control(root, number, kind=None):
    return next(c for c in root.iter('control') if c.get('id') == str(number) and kind in (None, c.get('type')))


def said(c):
    return (c.findtext('label') or '') + (c.findtext('info') or '')


class WhatKodiFillsTests(unittest.TestCase):
    def test_the_channels(self):
        root = window(CHANNELS)
        rows = control(root, 50, 'list')
        self.assertEqual(root.findtext('defaultcontrol'), '50')
        self.assertEqual(rows.find('viewtype').get('label'), '537')
        self.assertEqual(rows.findtext('onleft'), '9000')           # the side menu
        control(root, 29)
        self.assertIn('PVRSideBlade', [i.text for i in root.iter('include')])
        self.assertTrue(any(c.get('type') == 'videowindow' for c in root.iter('control')))

    def test_the_guide(self):
        root = window(GUIDE)
        grid = control(root, 10, 'epggrid')
        self.assertEqual((root.findtext('defaultcontrol'), root.findtext('views')), ('10', '10'))
        for part in ('rulerlayout', 'progresstexture', 'channellayout', 'focusedchannellayout', 'itemlayout', 'focusedlayout'):
            self.assertIsNotNone(grid.find(part), part)
        self.assertEqual((grid.findtext('timeblocks'), grid.findtext('rulerunit')), ('34', '6'))
        for part in ('itemlayout', 'focusedlayout'):            # Kodi makes the controls 1 to 14 as long as the programme lasts
            for c in grid.find(part).iter('control'):
                self.assertIn(int(c.get('id') or 0), range(1, 15), part)
        for number in (29, 30):
            control(root, number, 'label')
        self.assertIn('PVRSideBlade', [i.text for i in root.iter('include')])

    def test_every_button_of_one_programme_is_there_as_before(self):
        def buttons(root):
            return [(b.get('id'), b.findtext('label'), b.findtext('visible')) for b in control(root, 9000).iter('control') if b.get('type') == 'button']
        now, before = window(ABOUT), window(ABOUT, opened('onyx3') / 'xml')
        self.assertEqual(buttons(now), buttons(before))
        self.assertEqual({b[0] for b in buttons(now)}, {'5', '10', '4', '8', '6', '9'})
        self.assertEqual(now.findtext('defaultcontrol'), '9000')

    def test_the_two_lists_over_the_picture(self):
        for name, left in ((OVER, 'PreviousChannelGroup'), (TODAY, 'close')):
            root = window(name)
            rows = control(root, 11, 'list')
            self.assertEqual(root.findtext('defaultcontrol'), '11', name)
            self.assertEqual(rows.findtext('onleft'), left, name)
            self.assertEqual((rows.findtext('onup'), rows.findtext('ondown')), ('11', '11'), name)

    def test_the_look_before_gets_its_own_windows_back(self):
        for name in WINDOWS:
            self.assertTrue((opened('onyx3') / 'xml' / name).is_file(), name)


class WhatIsReadTests(unittest.TestCase):
    def test_a_long_name_keeps_its_beginning(self):
        """Kodi cuts a label that is too long at its left end, or at its right one when it stands on the right: of a Hebrew name that is the beginning."""
        found = 0
        for name in WINDOWS:
            for layout in (x for x in window(name).iter() if x.tag in LAYOUTS):
                for c in layout.iter('control'):
                    if re.fullmatch(r'\$INFO\[ListItem\.(Label|Title|ChannelName)\]|ListItem\.(Label|Title|ChannelName)', said(c)):
                        self.assertEqual(c.get('type'), 'textbox', (name, said(c)))
                        self.assertEqual(c.findtext('autoscroll'), 'false', (name, said(c)))
                        found += 1
        self.assertGreater(found, 14)

    def test_every_channel_of_the_list_over_the_picture_has_its_name(self):
        """Until 3.0.2 a channel with a sign of its own stood there without a name, unless the eye was on it."""
        for layout in ('itemlayout', 'focusedlayout'):
            names = [c.findtext('visible') for c in control(window(OVER), 11).find(layout).iter('control') if 'ListItem.ChannelName' in said(c)]
            self.assertEqual(names, ['ListItem.HasEpg', '!ListItem.HasEpg'], layout)

    def test_what_is_over_does_not_look_as_if_it_were_on(self):
        for name, number in ((GUIDE, 10), (TODAY, 11)):
            layout = control(window(name), number).find('itemlayout')
            lit = [c.findtext('visible') for c in layout.iter('control') if c.get('type') == 'image' and c.findtext('visible')]
            self.assertTrue(lit, name)
            for v in lit:
                self.assertIn('Integer.IsGreater(ListItem.Progress,0) + !' + OVER_NOW, v, name)
            names = {c.findtext('visible') for c in layout.iter('control') if c.get('type') == 'textbox'}
            self.assertEqual(names, {OVER_NOW, '!' + OVER_NOW}, name)

    def test_the_progress_is_a_number_and_not_a_word(self):
        """ListItem.Progress has no text of its own: String.IsEqual(...) on it is never true."""
        for name in WINDOWS:
            self.assertNotRegex((XML / name).read_text('utf-8'), r'String\.[A-Za-z]+\([^)]*ListItem\.Progress')

    def test_there_is_something_to_read_without_a_guide(self):
        text = (XML / CHANNELS).read_text('utf-8')
        self.assertIn('אין מידע על מה שמשודר בערוץ', text)
        self.assertIn('אין מידע נוסף על התוכנית', (XML / ABOUT).read_text('utf-8'))

    def test_nobody_reads_other_or_unknown(self):
        genre = next(v for v in window('Includes_POVIL_Home.xml').iter('variable') if v.get('name') == 'PvrGenre')
        first = genre[0]
        self.assertEqual((first.get('condition'), first.text), ('String.IsEqual(ListItem.Genre,$LOCALIZE[19499])', None))
        for name in WINDOWS:
            self.assertNotIn('$INFO[ListItem.Genre', (XML / name).read_text('utf-8'), name)


class OverThePictureTests(unittest.TestCase):
    def setUp(self):
        self.roots = [window('VideoFullScreen.xml'), window('Includes_POVIL_Home.xml')]

    def test_the_channel_and_its_hours_stand_under_the_programme(self):
        line = next(v for v in self.roots[1].iter('variable') if v.get('name') == 'POVIL_OSD_Episode')
        own = next(x for x in line if x.get('condition') == 'VideoPlayer.HasEpg')
        self.assertTrue(own.text.startswith('$INFO[VideoPlayer.ChannelName]'))
        self.assertIn('VideoPlayer.StartTime', own.text)

    def test_a_channel_says_what_comes_next_and_a_film_its_year(self):
        for root in self.roots:
            for of_film, of_channel in (('$INFO[VideoPlayer.Year]$INFO[VideoPlayer.Genre,  •  ]', 'VideoPlayer.NextTitle'), ('$INFO[Player.FinishTime,מסתיים', '$INFO[VideoPlayer.EndTime,מסתיים')):
                film = [c for c in root.iter('control') if c.get('type') == 'label' and said(c).startswith(of_film)]
                channel = [c for c in root.iter('control') if c.get('type') == 'label' and of_channel in said(c)]
                self.assertEqual((len(film), len(channel)), (1, 1), of_film)
                self.assertIn('!VideoPlayer.HasEpg', [v.text for v in film[0].findall('visible')])
                self.assertTrue(all('VideoPlayer.HasEpg + !String.IsEmpty(VideoPlayer.' in v.text for v in channel[0].findall('visible')))
                for k in ('left', 'top', 'width', 'height', 'font'):
                    self.assertEqual(film[0].findtext(k), channel[0].findtext(k), k)


class TheTelevisionTests(unittest.TestCase):
    def sets(self, name):
        return [g for g in window(name).iter('control') if g.get('description') in ('live', 'radio')]

    def test_it_stands_there_without_the_script(self):
        """The set comes with the skin; the script only lays the channel's sign into its glass."""
        for name in (CHANNELS, GUIDE, ABOUT):
            sets = self.sets(name)
            self.assertEqual([g.get('description') for g in sets], ['live', 'radio'], name)
            for g in sets:
                conditions = ' '.join(v.text for v in g.findall('visible'))
                self.assertNotIn('Property(d.', conditions, name)
                self.assertIn('Window.IsActive(RadioChannels)', conditions, name)
                pictures = [c.find('texture') for c in g if c.get('type') == 'image']
                body = pictures[-1]
                self.assertTrue(body.text.endswith('f_%s.jpg' % g.get('description')), name)
                self.assertTrue(body.get('diffuse').endswith('own/o_%s.png' % g.get('description')), name)
        for n in ('f_live.jpg', 'f_radio.jpg', 'own/o_live.png', 'own/o_lives.png', 'own/o_radio.png', 'own/o_radios.png', 'now.png'):
            self.assertTrue((SKIN / 'media/povil/deep' / n).is_file(), n)

    def test_the_radio_stands_there_when_it_is_the_radio(self):
        for name in (CHANNELS, GUIDE, ABOUT):
            live, radio = (g.findtext('visible') for g in self.sets(name))
            self.assertTrue(live.startswith('!['), name)
            self.assertTrue(radio.startswith('['), name)

    def test_the_line_of_the_loop_only_asks_for_the_sign(self):
        text = {v.get('name'): [x.text for x in v] for v in window('Includes_POVIL_Home.xml').iter('variable') if v.get('name', '').startswith('Pvr')}
        for name in ('List', 'Guide', 'About'):
            dial, sign = text['Pvr%sSign' % name]
            self.assertRegex(dial, '^dial\u00b6[^\u00b6]*Icon[^\u00b6]*\u00b6[^\u00b6]*ChannelName')
            self.assertRegex(sign, '^sign\u00b6[^\u00b6]*Icon[^\u00b6]*\u00b6[^\u00b6]*ChannelName')

    def test_a_channel_that_plays_is_seen_in_the_frame(self):
        root = window(CHANNELS)
        for g in self.sets(CHANNELS):
            self.assertIn('!Player.HasVideo', g.findtext('visible'))
        plays = next(g for g in root.iter('control') if any(c.get('type') == 'videowindow' for c in g))
        self.assertEqual(plays.findtext('visible'), 'Player.HasVideo')
        w = next(c for c in plays if c.get('type') == 'videowindow')
        self.assertAlmostEqual(int(w.findtext('width')) / int(w.findtext('height')), 16 / 9, places=1)


of_the_look_before(globals(),
                   'TheTelevisionTests.test_the_line_of_the_loop_only_asks_for_the_sign',
                   'TheTelevisionTests.test_the_radio_stands_there_when_it_is_the_radio',
                   'TheTelevisionTests.test_a_channel_that_plays_is_seen_in_the_frame',
                   'TheTelevisionTests.test_it_stands_there_without_the_script')


if __name__ == '__main__':
    unittest.main()
