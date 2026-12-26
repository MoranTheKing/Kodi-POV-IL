"""Onyx 1.0.57: the player's subtitle-sync button opens a panel that moves the subtitle by a tenth of a second or a
whole second (tools/skin_onyx/gen_sync.py, window 1172).

Field (10 Dec 2026): Kodi's own offset slider moves a tenth per press, so a subtitle three seconds off took thirty
presses.  The panel's arrows send Kodi's own subtitledelayplus/minus (ten for a second): the same delay Kodi saves
per file and MoranSubs learns from.  Built-ins only: Onyx alone (no Wizard, no MoranSubs) is a real setup."""
import importlib.util
import os
import sys
import tempfile
import unittest
from onyx_windows import window, window_text
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
XML = ROOT / 'skin.povil.onyx/xml'
TOOLS = ROOT / 'tools/skin_onyx'
PLUS, MINUS = 'Action(subtitledelayplus)', 'Action(subtitledelayminus)'


def generator():
    sys.path.insert(0, str(TOOLS))
    try:
        spec = importlib.util.spec_from_file_location('gen_sync_under_test', TOOLS / 'gen_sync.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(TOOLS))
    return module


class SyncPanel(unittest.TestCase):

    def setUp(self):
        self.root = window(XML / 'Custom_POVILSync.xml')
        self.controls = {c.get('id'): c for c in self.root.iter('control') if c.get('id')}

    def texts(self, control, tag):
        return [e.text for e in control.findall(tag)]

    def test_the_panel_and_all_buttons_fit_the_window(self):
        group = self.root.find('controls/control')
        panel = group.find('control')
        self.assertGreater(int(panel.findtext('width')), 0)
        self.assertLessEqual(int(group.findtext('left')) + int(panel.findtext('width')), 1920)
        for button in group.findall("control[@type='button']"):
            self.assertGreaterEqual(int(button.findtext('left')), 0)
            self.assertLessEqual(int(button.findtext('left')) + int(button.findtext('width')),
                                 int(panel.findtext('width')))

    def test_the_arrows_move_a_tenth_or_a_second_and_never_the_focus(self):
        self.assertEqual(self.root.get('id'), '1172')
        self.assertEqual(self.root.findtext('defaultcontrol'), '100')
        for cid in ('100', '101', '102', '103', '104'):
            control = self.controls[cid]
            self.assertEqual(self.texts(control, 'onright'), [PLUS], cid)
            self.assertEqual(self.texts(control, 'onleft'), [MINUS], cid)
            self.assertEqual(self.texts(control, 'onup'), [PLUS] * 10, cid)
            self.assertEqual(self.texts(control, 'ondown'), [MINUS] * 10, cid)

    def test_ok_closes_and_each_pill_moves_its_own_step(self):
        self.assertEqual(self.texts(self.controls['100'], 'onclick'), ['Dialog.Close(1172)'])
        for cid, label, clicks in (('101', '-1', [MINUS] * 10), ('102', '-0.1', [MINUS]),
                                   ('103', '+0.1', [PLUS]), ('104', '+1', [PLUS] * 10)):
            self.assertEqual(self.controls[cid].findtext('label'), label)
            self.assertEqual(self.texts(self.controls[cid], 'onclick'), clicks, cid)
        lefts = [int(self.controls[c].findtext('left')) for c in ('101', '102', '103', '104')]
        self.assertEqual(lefts, sorted(lefts), 'minus on the left, plus on the right, as Kodi\'s slider')

    def test_the_panel_leaves_the_subtitle_in_view_and_shows_the_delay(self):
        group = self.root.find('controls/control')
        top = int(group.findtext('top'))
        panel = group.find('control')
        height = int(panel.findtext('height'))
        self.assertLessEqual(top + height, 540, 'subtitles are drawn at the bottom')
        # povil/panel.png fades out over its outer ~25 px: what shows of it starts below MoranSubs' status line
        # (y 35-183), and every label and button sits inside it (the second hint line spilled out at 300 high)
        self.assertGreaterEqual(top, 60)
        for c in (c for c in group.findall('control') if c.get('type') != 'image'):
            y, h = int(c.findtext('top')), int(c.findtext('height'))
            self.assertGreaterEqual(y, 24, c.findtext('label'))
            self.assertLessEqual(y + h, height - 30, c.findtext('label'))
        labels = [c.findtext('label') for c in self.root.iter('control') if c.get('type') == 'label']
        self.assertIn('$INFO[Player.SubtitleDelay]', labels)
        self.assertFalse(any('Wizard' in (c.text or '') or 'kodipovil' in (c.text or '')
                             for c in self.root.iter() if c.tag in ('onclick', 'onup', 'ondown', 'onleft', 'onright')))

    def test_every_sync_button_of_the_player_opens_the_panel(self):
        root = window(XML / 'VideoOSD.xml')
        buttons = [c for c in root.iter('control') if c.get('type') == 'button'
                   and any('povil/osd/sync_' in (t.text or '') for t in c.findall('texturenofocus'))]
        self.assertEqual(sorted(c.get('id') for c in buttons), ['7023', '7111', '7158', '7197'])
        for button in buttons:
            # the controls close at once first: an action sent during their closing animation is lost
            self.assertEqual(self.texts(button, 'onclick'), ['Dialog.Close(VideoOSD,true)', 'ActivateWindow(1172)'])
        self.assertNotIn('Action(SubtitleDelay)', window_text(XML / 'VideoOSD.xml'))


if __name__ == '__main__':
    unittest.main()
