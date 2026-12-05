"""Onyx 1.0.42: the favourites screen's "המועדפים שלי" row on Onyx without the Wizard.

A viewer, Dec 2026 (Onyx on its own on his CoreELEC box): "in the favourites I don't see below what I added -- only when I
press the favourites button". The row asked the Wizard's favourites_row route, which a Kodi with the skin alone does not
have, and stayed empty. Now, while the Wizard is not enabled, the row reads Kodi's own favourites:// (left to right, as
Kodi lists it); with the Wizard enabled, the Wizard's route as before.
QA Kodi 21: Kodi's System.HasAddon stays true for a disabled add-on (the row kept the Wizard's route and its old items);
System.AddonIsEnabled is false both for a disabled add-on and for one not installed. With the Wizard disabled the row
showed all 32 favourites, the first on the left, and a press on POV opened POV; with the Wizard enabled again, the
Wizard's row, the first favourite on the right.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INCLUDES = ROOT / 'skin.povil.onyx/xml/Includes_POVIL_Home.xml'
ON = 'System.AddonIsEnabled(plugin.program.kodipovilwizard)'
ROUTE = 'plugin://plugin.program.kodipovilwizard/?mode=favourites_row&amp;'


def path_variables():
    text = INCLUDES.read_text(encoding='utf-8')
    return {name: re.findall(r'<value condition="([^"]*)">([^<]*)</value>', body)
            for name, body in re.findall(r'<variable name="(POVIL_Path_\d+)">(.*?)</variable>', text, re.S)}


class FavouritesRowAlone(unittest.TestCase):
    def test_every_slot_that_can_show_the_row_has_kodis_own_list_without_the_wizard(self):
        slots = 0
        for name, values in path_variables().items():
            routes = [i for i, (_cond, path) in enumerate(values) if path.startswith(ROUTE)]
            if not routes:
                continue
            slots += 1
            self.assertEqual(len(routes), 1, name)
            i = routes[0]
            cond = values[i][0]
            self.assertIn(' + %s + ' % ON, cond, '%s: the Wizard\'s route only while the Wizard is enabled' % name)
            fallback_cond, fallback_path = values[i + 1]
            self.assertEqual(fallback_path, 'favourites://', name)
            self.assertEqual(fallback_cond, cond.replace(' + %s + ' % ON, ' + !%s + ' % ON),
                             '%s: the same slot and the same lazy gate, the Wizard not enabled' % name)
        self.assertEqual(slots, 8, 'the favourites screen\'s eight slots (the viewer may order its rows)')

    def test_not_has_addon_which_stays_true_for_a_disabled_wizard(self):
        for name, values in path_variables().items():
            for cond, path in values:
                if path.startswith(ROUTE) or path == 'favourites://':
                    self.assertNotIn('System.HasAddon(plugin.program.kodipovilwizard)', cond, name)

    def test_the_generator_says_so(self):
        source = (ROOT / 'tools/skin_onyx/gen_home.py').read_text(encoding='utf-8')
        self.assertIn("WIZARD_ON = '%s'" % ON, source)
        self.assertIn("FAV_FALLBACK = 'favourites://'", source)
        self.assertIn("ALONE = {FAV_ROW: (FAV_FALLBACK, ''),", source)
        self.assertIn("rows=[('המועדפים שלי', FAV_ROW, 'square', True),", source)

    def test_the_sort_chip_only_while_the_wizard_is_enabled(self):
        """The order of POV's favourites is the Wizard's patch to POV (POV has no such setting): on Onyx alone the
        chip would only log an error, so it shows while the Wizard is enabled (review of Onyx 1.0.42)."""
        home = (ROOT / 'skin.povil.onyx/xml/Home.xml').read_text(encoding='utf-8')
        chips = re.findall(r'<control type="button" id="\d+"[^>]*>(?:(?!</control>).)*?mode=pov_favorites_order'
                           r'(?:(?!</control>).)*?</control>', home, re.S)
        self.assertTrue(chips)
        for chip in chips:
            visible = re.search(r'<visible>([^<]*)</visible>', chip).group(1)
            self.assertIn(ON, visible)


if __name__ == '__main__':
    unittest.main()
