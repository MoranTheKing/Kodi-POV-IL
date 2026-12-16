"""Onyx 1.0.58: the button "החלפת נגן" in every player works without the Wizard.

A viewer with Onyx alone (installed from the zip, on CoreELEC, Dec 2026): "I have only one player". The settings tile
"סוג נגן" already opened the skin's own list (window 1161, tools/skin_onyx/gen_standalone.py) without the Wizard, but
the button inside every player only called the Wizard (plugin.program.kodipovilwizard ?mode=player_style), which is
not there -- so it did nothing. Now the button calls the Wizard where it is enabled, and opens window 1161 otherwise;
a choice made over the player's controls closes them, as the Wizard's onyx_player_style.choose does, so the new
player's controls open next time (the focus was on a button the new player does not have).
"""
import sys
import unittest
from onyx_windows import window, window_text
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / 'skin.povil.onyx'
TOOLS = ROOT / 'tools/skin_onyx'
sys.path.insert(0, str(TOOLS))
import gen_osd_styles as S  # noqa: E402
import gen_standalone as G  # noqa: E402
sys.path.remove(str(TOOLS))

WIZARD_ON = 'System.AddonIsEnabled(plugin.program.kodipovilwizard)'
WANT = [(WIZARD_ON, 'RunPlugin(plugin://plugin.program.kodipovilwizard/?mode=player_style)'),
        ('!' + WIZARD_ON, 'SetProperty(povil.choice,player,home)'),
        ('!' + WIZARD_ON, 'ActivateWindow(1161)')]


def clicks(control):
    return [(c.get('condition') or '', c.text) for c in control.findall('onclick')]


class SwitchButtonTests(unittest.TestCase):
    def setUp(self):
        self.osd = window(SKIN / 'xml/VideoOSD.xml')

    def switch_buttons(self):
        found = {}
        for group in self.osd.iter('control'):
            name = group.get('description')
            if group.get('type') != 'group' or not name or not (name == 'the Onyx player' or name.startswith('player style: ')):
                continue
            for control in group.iter('control'):
                sent = [c.text for c in control.findall('onclick')]
                if any('mode=player_style' in (t or '') for t in sent):
                    found.setdefault(name, []).append(control)
        return found

    def test_every_player_has_one_switch_that_works_with_and_without_the_wizard(self):
        found = self.switch_buttons()
        self.assertEqual(sorted(found), sorted(['the Onyx player'] + ['player style: %s' % s for s in S.STYLES]))
        for name, buttons in found.items():
            with self.subTest(name):
                self.assertEqual(len(buttons), 1)
                self.assertEqual(clicks(buttons[0]), WANT)

    def test_no_player_button_calls_the_player_style_mode_unconditionally(self):
        for control in self.osd.iter('control'):
            for c in control.findall('onclick'):
                if 'mode=player_style' in (c.text or ''):
                    self.assertEqual(c.get('condition'), WIZARD_ON)

    def test_the_wizard_is_asked_whether_it_is_enabled_not_whether_it_is_installed(self):
        # Kodi 21: System.HasAddon is true for a disabled add-on, which answers nothing
        self.assertEqual(S.WIZARD_ON, WIZARD_ON)
        self.assertNotIn('HasAddon', ' '.join(c for c, _a in S.SWITCH))


class ChoiceWindowTests(unittest.TestCase):
    def setUp(self):
        self.win = window(SKIN / 'xml/Custom_POVILChoice.xml')

    def test_the_window_is_a_dialog_with_the_id_the_button_opens(self):
        self.assertEqual(self.win.get('type'), 'dialog')
        self.assertEqual(self.win.get('id'), '1161')

    def test_each_player_choice_sets_closes_and_closes_the_player_controls_when_open(self):
        radios = [c for c in self.win.iter('control') if c.get('type') == 'radiobutton' and 7710 <= int(c.get('id')) < 7730]
        self.assertEqual(len(radios), len(G.PLAYERS))
        for radio, (value, _name) in zip(radios, G.PLAYERS):
            with self.subTest(value or 'onyx'):
                first = 'Skin.SetString(POVILPlayer,%s)' % value if value else 'Skin.Reset(POVILPlayer)'
                self.assertEqual(clicks(radio), [('', first), ('', 'Dialog.Close(1161)'),
                                                 ('Window.IsActive(videoosd)', 'Dialog.Close(videoosd,true)')])

    def test_the_screens_choices_are_unchanged(self):
        # the same window also lists the top bar's screens: a toggle each, the window stays open
        for radio in (c for c in self.win.iter('control') if c.get('type') == 'radiobutton' and int(c.get('id')) >= 7730):
            sent = clicks(radio)
            self.assertEqual(len(sent), 1)
            self.assertTrue(sent[0][1].startswith('Skin.ToggleSetting(POVILHideTab_'))

    def test_the_players_listed_are_onyx_s_own_and_the_ones_the_skin_draws(self):
        self.assertEqual(G.PLAYERS[0][0], '')
        self.assertEqual(sorted(v for v, _n in G.PLAYERS if v), sorted(S.STYLES))


if __name__ == '__main__':
    unittest.main()
