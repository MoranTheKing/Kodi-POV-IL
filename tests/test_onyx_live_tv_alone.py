"""Onyx 1.0.44: the live screen's "ערוצי ה-IPTV שלי" row on Onyx without the Wizard.

The follow-up to the favourites row (Onyx 1.0.42): the row of the viewer's own TV channels (IPTV Simple and the like,
Kodi's live TV) asked the Wizard's pvr_row route, which a Kodi with the skin alone does not have -- the row stayed
empty while the chip "IPTV שלי" (Kodi's own TV channels window) worked. Now, while the Wizard is not enabled, the row
reads Kodi's own list of all its TV channels (pvr://channels/tv/*: left to right as Kodi lists them, a press plays
the channel), and only once Kodi has its channels (povil.pvr, the skin's own timer): without live
TV nothing is asked and the row stays hidden. With the Wizard enabled, the Wizard's route as before.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / 'skin.povil.onyx/xml'
ON = 'System.AddonIsEnabled(plugin.program.kodipovilwizard)'
ROUTE = 'plugin://plugin.program.kodipovilwizard/?mode=pvr_row&amp;'
FALLBACK = 'pvr://channels/tv/*'
READY = '!String.IsEmpty(Window(home).Property(povil.pvr))'


def path_variables():
    text = (SKIN / 'Includes_POVIL_Home.xml').read_text(encoding='utf-8')
    return {name: re.findall(r'<value condition="([^"]*)">([^<]*)</value>', body)
            for name, body in re.findall(r'<variable name="(POVIL_Path_\d+)">(.*?)</variable>', text, re.S)}


def row_id():
    """The live screen's own-channels row: the one container whose address is the Wizard's pvr_row route."""
    name, = [name for name, values in path_variables().items() if any(path.startswith(ROUTE) for _cond, path in values)]
    return name[len('POVIL_Path_'):]


class LiveTvRowAlone(unittest.TestCase):
    def test_the_row_reads_kodis_own_channels_without_the_wizard(self):
        found = {name: values for name, values in path_variables().items()
                 if any(path.startswith(ROUTE) for _cond, path in values)}
        self.assertEqual(len(found), 1, 'the live screen\'s one row')
        (name, values), = found.items()
        values = [v for v in values if 'none.xsp' not in v[1]]          # (Onyx 5.0.1: a row that was hidden lets go of what it held -- test_onyx5_live.py)
        self.assertEqual(len(values), 2, name)
        (cond, path), (fallback_cond, fallback_path) = values
        self.assertTrue(path.startswith(ROUTE), name)
        self.assertIn('p=$INFO[Window(home).Property(povil.pvr)]', path, 'reloads once Kodi has its channels')
        self.assertTrue(cond == ON, '%s: the Wizard\'s route only while the Wizard is enabled' % name)
        self.assertEqual(fallback_path, FALLBACK, name)
        self.assertEqual(fallback_cond, '!%s + %s' % (ON, READY),
                         '%s: the same lazy gate, the Wizard not enabled, and Kodi has its channels' % name)

    def test_kodi_is_not_asked_before_it_has_channels(self):
        """povil.pvr is set by the skin's own timer (not the Wizard's) once Kodi has its TV channels."""
        timers = (SKIN / 'Timers.xml').read_text(encoding='utf-8')
        timer = re.search(r'<timer>\s*<name>povil_pvr</name>(.*?)</timer>', timers, re.S).group(1)
        self.assertIn('<start reset="true">PVR.HasTVChannels + String.IsEmpty(Window(home).Property(povil.pvr))</start>', timer)
        self.assertIn('<onstart>SetProperty(povil.pvr,1,home)</onstart>', timer)
        self.assertNotIn('kodipovilwizard', timer)

    def test_the_first_200_channels_as_the_wizards_route_and_more_in_kodis_tv_channels_window(self):
        """Kodi's own list holds every channel -- a provider's may hold thousands (review of Onyx 1.0.44): the row's
        list asks Kodi for the first 200, as many as the Wizard's route lists; no other row is capped. Past them Kodi
        ends the row with "עוד...", all the channels: opened in Kodi's TV channels window (as the chip "IPTV שלי"),
        not the videos window's grid of bare folders (QA Kodi, 250 channels)."""
        home = (SKIN / 'Home.xml').read_text(encoding='utf-8')
        rid = row_id()
        self.assertIn('<content target="tvchannels" limit="200">$VAR[POVIL_Path_%s]</content>' % rid, home)
        self.assertEqual(home.count(' limit="200"'), 1)
        self.assertEqual(home.count('<content target="tvchannels"'), 1, 'the other rows keep the videos window')

    def test_a_channel_with_no_guide_shows_the_tabs_words_not_kan_11s_programme(self):
        """The hero's plot: the row on screen decides. A channel with no guide showed the programme Kan 11 had on in
        the tab's first row (QA Kodi); now the live tab's own words. A film still shows its own plot first."""
        text = (SKIN / 'Includes_POVIL_Home.xml').read_text(encoding='utf-8')
        body = re.search(r'<variable name="POVIL_HeroPlot">(.*?)</variable>', text, re.S).group(1)
        values = re.findall(r'<value condition="([^"]*)">([^<]*)</value>', body)
        rid = row_id()
        focus = '[Control.HasFocus(%s) | ' % rid
        own = [i for i, (cond, _v) in enumerate(values) if cond.startswith(focus)]
        self.assertEqual(len(own), 3, 'its plot, its plot outline, then the tab\'s words')
        self.assertIn('Container(%s).ListItem.Plot)' % rid, values[own[0]][0])
        self.assertIn('Container(%s).ListItem.PlotOutline)' % rid, values[own[1]][0])
        self.assertEqual(values[own[2]], (values[own[0]][0].split(' + !String.IsEmpty(')[0], 'ערוצי הטלוויזיה והרדיו בשידור חי.'))
        first_row = [i for i, (cond, _v) in enumerate(values) if 'Container(5041).ListItem.Plot)' in cond]
        self.assertTrue(all(i > own[2] for i in first_row if not values[i][0].startswith('[Control.HasFocus(5041)')),
                        'the first row\'s plot (the tab-wide fallback) comes after the channel row has decided')

    def test_the_tv_channels_window_names_the_group_without_kodis_client_number(self):
        """Onyx 1.0.45: the heading showed "ערוצי טלוויזיה (כל הערוצים@-1)" -- Container.FolderName, which Kodi 21 writes
        as name@client. Kodi gives the group's own name to control 29 of the window (QA Kodi: "כל הערוצים")."""
        window = (SKIN / 'MyPVRChannels.xml').read_text(encoding='utf-8')
        self.assertEqual(len(re.findall(r'<control type="label" id="29">', window)), 1)
        text = (SKIN / 'Includes_Variables.xml').read_text(encoding='utf-8')
        body = re.search(r'<variable name="GlobalHeadings"[^>]*>(.*?)</variable>', text, re.S).group(1)
        values = dict(re.findall(r'<value condition="([^"]*)">([^<]*)</value>', body))
        self.assertEqual(values['Window.IsVisible(MyPVRChannels.xml)'], '$LOCALIZE[10700]$INFO[Control.GetLabel(29), (,)]')
        self.assertEqual(values['Window.IsActive(RadioChannels)'], '$LOCALIZE[10705]$INFO[Control.GetLabel(29), (,)]')
        conditions = [cond for cond, _v in re.findall(r'<value condition="([^"]*)">([^<]*)</value>', body)]
        self.assertLess(conditions.index('Window.IsActive(RadioChannels)'),
                        conditions.index('Window.IsVisible(MyPVRChannels.xml)'), 'the radio channels share the window file')
        self.assertNotIn('Container.FolderName])', values['Window.IsVisible(MyPVRChannels.xml)'])

    def test_not_has_addon_which_stays_true_for_a_disabled_wizard(self):
        for name, values in path_variables().items():
            for cond, path in values:
                if path.startswith(ROUTE) or path == FALLBACK:
                    self.assertNotIn('System.HasAddon(plugin.program.kodipovilwizard)', cond, name)

    def test_the_generator_says_so(self):
        source = (ROOT / 'tools/skin_onyx/gen_home.py').read_text(encoding='utf-8')
        self.assertIn("PVR_FALLBACK = 'pvr://channels/tv/*'", source)
        self.assertIn("PVR_ROW: (PVR_FALLBACK, ' + %s')}" % READY, source)
        self.assertIn("('ערוצי ה-IPTV שלי', PVR_ROW, 'square', True)", source)
        self.assertIn("PVR_LIMIT = 200", source)
        self.assertIn("PVR_TARGET = 'tvchannels'", source)


if __name__ == '__main__':
    unittest.main()
