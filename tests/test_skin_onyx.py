"""skin.povil.onyx: the package, the generated XML, and the Wizard pieces it relies on."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
import zlib
from onyx_looks import of_the_look_before
from onyx_windows import classic, flat
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / 'skin.povil.onyx'
XML = SKIN / 'xml'
TOOLS = ROOT / 'tools' / 'skin_onyx'
PATCHES = ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs' / 'patches'
LIBS = ROOT / 'plugin.program.kodipovilwizard' / 'resources' / 'libs'


def player_xml(style=0):
    root = flat(ET.parse(XML / 'VideoOSD.xml').getroot())
    controls = root.find('controls')
    selectors = controls.findall('include')
    if [s.text for s in selectors] != ['StudioPlayer%d' % i for i in range(5)]:
        raise AssertionError('Unexpected player selection')
    parts = ET.parse(XML / 'Includes_POVIL_Home.xml')
    body = parts.find("include[@name='%s']" % selectors[style].text)
    controls[:] = list(body)
    return root


class SkinPackageTests(unittest.TestCase):
    def test_every_xml_file_parses(self):
        for path in sorted(XML.glob('*.xml')):
            with self.subTest(path.name):
                ET.parse(path)

    def test_addon_identity_and_dependencies(self):
        root = ET.parse(SKIN / 'addon.xml').getroot()
        self.assertEqual(root.get('id'), 'skin.povil.onyx')
        self.assertEqual([i.get('addon') for i in root.iter('import')], ['xbmc.gui'])
        res = root.find("extension[@point='xbmc.gui.skin']/res")
        self.assertEqual(res.get('folder'), 'xml', 'the Wizard looks for Home.xml in xml/')

    def test_within_the_release_limits(self):
        files = [p for p in SKIN.rglob('*') if p.is_file()]
        self.assertLessEqual(len(files), 4000)
        self.assertLessEqual(sum(p.stat().st_size for p in files), 60 * 1024 * 1024)
        # The limits are those of the installer since Wizard 0.5.104. One that is older refuses the skin once, updates itself in the same
        # round, and takes the skin at its next start: nothing else of that round is held up.
        packer = (ROOT / '.github/scripts/build_addons.py').read_text(encoding='utf-8')
        self.assertIn('len(files) > 4000 or sum(sizes) > 60 * 1024 * 1024', packer)
        self.assertLessEqual(sum(len(zlib.compress(p.read_bytes(), 9)) for p in files), 39 * 1024 * 1024, 'the package: 40 MB')
        self.assertFalse([p for p in files if p.suffix == '.pyc' or '__pycache__' in p.parts])

    def test_every_build_texture_exists(self):
        used = set()
        for path in XML.glob('*.xml'):
            used.update(re.findall(r'povil/[A-Za-z0-9_/]+\.(?:png|jpg)', path.read_text(encoding='utf-8')))
        self.assertTrue(used)
        missing = sorted(t for t in used if not (SKIN / 'media' / t).is_file())
        self.assertEqual(missing, [])

    def test_every_font_is_defined(self):
        fonts = ET.parse(XML / 'Font.xml').getroot()
        defined = {f.findtext('name') for f in fonts.find("fontset[@id='Default']").iter('font')}
        for name in defined:
            filename = fonts.find("fontset[@id='Default']/font[name='%s']" % name).findtext('filename')
            self.assertTrue((SKIN / 'fonts' / filename).is_file() or filename == 'special://xbmc/media/Fonts/arial.ttf', filename)          # (Kodi's own: names in letters the skin's font does not have)
        used = set()
        for path in XML.glob('*.xml'):
            used.update(re.findall(r'<font>([A-Za-z0-9_]+)</font>', path.read_text(encoding='utf-8')))
        self.assertEqual(sorted(used - defined), [])

    def test_hebrew_strings(self):
        po = (SKIN / 'language' / 'resource.language.he_il' / 'strings.po').read_text(encoding='utf-8')
        self.assertGreater(po.count('msgstr "') - po.count('msgstr ""'), 180)

    def test_home_starts_the_wizard_profile_bootstrap(self):
        home = (XML / 'Home.xml').read_text(encoding='utf-8')
        self.assertIn('RunScript(special://skin/scripts/povil_wizard.py,profile_bootstrap.py)', home)
        self.assertIsNotNone(ET.parse(XML / 'Home.xml').getroot().find('controls'),
                             'child_profiles.install_home needs a root <controls>')

    def test_season_direction_button_returns_to_first_season_only_on_explicit_click(self):
        nav = ET.parse(XML / 'MyVideoNav.xml')
        button = nav.find(".//control[@id='4']")
        for event in ('onclick', 'altclick'):
            actions = button.findall(event)
            self.assertEqual(len(actions), 6)
            for view in (52, 54, 502):
                for index in (0, 1):
                    action, = (x for x in actions if x.text == 'SetFocus(%d,%d,absolute)' % (view, index))
                    gate = action.get('condition')
                    self.assertIn('Container.Content(seasons)', gate)
                    self.assertIn('String.StartsWith(Container.FolderPath,plugin://plugin.video.pov/)', gate)
                    self.assertIn('Control.IsVisible(%d)' % view, gate)
                    self.assertTrue(gate.endswith(' + %sContainer(%d).ListItemAbsolute(0).IsParentFolder'
                                                  % ('' if index else '!', view)))

    def test_ranked_row_aligns_after_late_source_change_until_the_viewer_browses(self):
        timers = {n.findtext('name'): n for n in ET.parse(XML / 'Timers.xml').iter('timer')}
        home = ET.parse(XML / 'Home.xml')
        includes = ET.parse(XML / 'Includes_POVIL_Home.xml')
        for rid, tab in [('5011', 'movies'), ('5021', 'tv')]:
            marker = 'povil.top.used.' + rid
            timer = timers['povil_rtl_' + rid]
            gate = timer.findtext('start')
            self.assertIn('String.IsEmpty(Window(home).Property(%s))' % marker, gate)
            self.assertIn('!Control.HasFocus(%s)' % rid, gate)
            self.assertIn('!Container(%s).IsUpdating' % rid, gate)
            self.assertIn('Integer.IsGreater(Container(%s).ListItem.Property(povil_rank),1)' % rid, gate)
            self.assertIn('Control.Move(%s,-$INFO[Container(%s).CurrentItem])' % (rid, rid),
                          [n.text for n in timer.findall('onstart')])
            row = home.find(".//control[@id='%s']" % rid)
            self.assertIn('SetProperty(%s,1,home)' % marker, [n.text for n in row.findall('onfocus')])
            actions = includes.find("include[@name='POVIL_Tab_%s']" % tab).iter('onfocus')
            clear, = (n for n in actions if n.text == 'ClearProperty(%s,home)' % marker)
            self.assertIn('!String.IsEqual(Window(home).Property(povil.tab),%s)' % tab, clear.get('condition'))

    def test_clock_ownership_during_transitions(self):
        common = ET.parse(XML / 'Includes.xml').find("include[@name='SystemClock']/control")
        blocked = ' '.join(n.text for n in common.findall('visible'))
        for window in ('home', 'videos', 'busydialog', 'busydialognocancel', 'progressdialog'):
            self.assertIn('Window.IsVisible(%s)' % window, blocked)
        self.assertNotIn('VisibleFadeEffect', [n.text for n in common.findall('include')])
        for filename, owner, count in [('Home.xml', 'home', 1), ('View_POVIL.xml', 'videos', 2)]:
            clocks = [n for n in ET.parse(XML / filename).iter('control')
                      if n.findtext('label') == '$INFO[System.Time]' and n.find('visible') is not None]          # (the wall of worlds and the children's room each have their own)
            self.assertEqual(len(clocks), count)
            for node in clocks:
                visible = node.findtext('visible')
                self.assertIn('Window.IsActive(%s)' % owner, visible)
                for dialog in ('busydialog', 'busydialognocancel', 'progressdialog', 'DialogExtendedProgressBar.xml'):
                    self.assertIn('!Window.IsVisible(%s)' % dialog, visible)
                self.assertIn('!Player.Caching', visible)

    def test_build_actions_are_wired(self):
        osd = ET.tostring(player_xml(), encoding='unicode')
        self.assertIn('RunScript(service.subtitles.kodipovilai,action=choose_subs)', osd)
        self.assertIn('kodipovilwizard/?mode=player_change_source', osd)
        self.assertIn('kodipovilwizard/?mode=player_episodes', osd)
        menu = (XML / 'DialogButtonMenu.xml').read_text(encoding='utf-8')
        for action in ('?action=force_close', '?mode=profile_skin', '?mode=profiles'):
            self.assertIn(action, menu)
        self.assertNotIn('<onclick>Quit()</onclick>', menu)
        keyboard = (XML / 'DialogKeyboard.xml').read_text(encoding='utf-8')
        self.assertIn('<onclick>VoiceRecognizer</onclick>', keyboard)
        self.assertIn('id="9010"', keyboard)

    def test_up_from_every_key_of_the_top_row_reaches_the_search_suggestions(self):
        # A viewer, Dec 2026: no way up to the suggestions while searching. Up from a
        # letter of the top row went round to the space bar; only the arrows and the
        # delete key went up to them.
        import xml.etree.ElementTree as ET
        root = ET.parse(str(XML / 'DialogKeyboard.xml')).getroot()
        rows = [g for g in root.iter('control')
                if g.get('type') == 'grouplist' and (g.findtext('description') or '') == '1st Row']
        self.assertEqual(len(rows), 1)
        keys = [c for c in rows[0] if c.tag == 'control']
        self.assertEqual(len(keys), 15)
        has = 'Integer.IsGreater(Container(9010).NumItems,0)'
        for key in keys:
            ups = {(u.get('condition'), u.text) for u in key.findall('onup')}
            self.assertIn(('!System.HasHiddenInput + ' + has, '9010'), ups, key.get('id'))
            self.assertEqual(len(ups), 2, key.get('id'))
            self.assertIn('[System.HasHiddenInput | !' + has + ']', {c for c, _ in ups}, key.get('id'))
        suggestions = [c for c in root.iter('control') if c.get('id') == '9010']
        self.assertEqual(suggestions[0].findtext('ondown'), '100')


def tab_include(tab_id):
    """The text of the include that draws a tab's button (gen_home.py tab_button_include)."""
    includes = (XML / 'Includes_POVIL_Home.xml').read_text(encoding='utf-8')
    return includes.split('<include name="POVIL_Tab_%s">' % tab_id)[1].split('</include>')[0]


class GeneratedXmlTests(unittest.TestCase):
    """The generated files are what the generators write (nobody edited them by hand)."""

    def test_down_and_up_skip_any_number_of_empty_rows(self):
        # favourites: saved shows (5063), then MDBList movies and shows (5064, 5065),
        # both empty without an MDBList account: Down must not land on a hidden row
        home = ET.parse(XML / 'Home.xml').getroot()
        lists = {c.get('id'): c for c in home.iter('control') if c.get('type') == 'list'}
        downs = [(n.get('condition'), n.text) for n in lists['5063'].findall('ondown')]
        # (then the viewer's own rows, 5066-5068, Onyx 1.0.25: empty unless set, skipped the same way)
        # (Onyx 5.0.1: the buttons of the row come first)
        self.assertEqual([t for _c, t in downs], ['SetFocus($VAR[F5strip])', '5064', '5065', '5066', '5067', '5068'])
        self.assertIn('!Integer.IsGreater(Container(5064).NumItems,0)', downs[2][0])
        ups = [(n.get('condition'), n.text) for n in lists['5065'].findall('onup')]
        # (the screen's first chip on the screen, wherever the viewer's chips stand -- Onyx 1.0.28)
        # (5.0.1: the way back is the way there: the buttons of the row above, then the row; from the first one the tab)
        self.assertEqual([t for _c, t in ups if 'F5strip' not in t], ['5064', '5063', '5062', '5061', 'SetFocus($VAR[F5tab])'])

    def test_the_touch_keymap_swipes_between_home_rows(self):
        import ast
        tree = ast.parse((SKIN / 'scripts' / 'onyx_tools.py').read_text(encoding='utf-8'))
        xml = next(node.value.value for node in tree.body if isinstance(node, ast.Assign)
                   and getattr(node.targets[0], 'id', '') == 'TOUCH_KEYMAP_XML')
        swipes = {s.get('direction'): s.text for s in ET.fromstring(xml).find('home').find('touch')}
        # a swipe gives the focus to a button nobody sees, which does the step at once (test_onyx_touch.py); no other
        # skin has a control with such a number, and there it moves nothing
        self.assertEqual(swipes, {'up': 'SetFocus(8691)', 'down': 'SetFocus(8692)',
                                  'left': 'SetFocus(8693)', 'right': 'SetFocus(8694)'})
        # the clock below still answers the keymap of a version before 4.0.1, until the new one is written
        home = (XML / 'Home.xml').read_text(encoding='utf-8')
        self.assertIn('System.Platform.Android', home.split('touchkeymap')[0].rsplit('<onload', 1)[1])
        self.assertIn('<onload>ClearProperty(povil.swipe,home)</onload>', home)
        timers = ET.parse(XML / 'Timers.xml').getroot()
        timer = next(t for t in timers.iter('timer') if t.findtext('name') == 'povil_swipe')
        acts = [(a.get('condition') or '', a.text) for a in timer.findall('onstart')]
        self.assertEqual([t for _c, t in acts], ['SetFocus($INFO[Window(home).Property(povil.focus)])', 'Action(Down)',
                                                 'Action(Up)', 'Action(Right)', 'Action(Left)', 'ClearProperty(povil.swipe,home)'])
        # a finger on the hero took the focus away: it goes back where it was first,
        # else Down would land on the window's default, the first tab
        self.assertIn('String.IsEmpty(System.CurrentControlId)', acts[0][0])
        self.assertIn('Window.IsActive(home)', acts[1][0])
        self.assertIn('Window.IsActive(home)', acts[2][0])

    def test_a_touch_outside_the_rows_leaves_them_where_they_were(self):
        home = ET.parse(XML / 'Home.xml').getroot()
        controls = {c.get('id'): c for c in home.iter('control') if c.get('id')}
        for cid in ('5031', '5032', '9112'):
            with self.subTest(cid):
                self.assertIn('SetProperty(povil.focus,%s,home)' % cid, [n.text for n in controls[cid].findall('onfocus')])
        # a tab's button: an include for any place on the bar (Onyx 1.0.28), its own id by $PARAM
        self.assertIn('<onfocus>SetProperty(povil.focus,$PARAM[id],home)</onfocus>', tab_include('movies'))
        text = classic('Home.xml').read_text(encoding='utf-8')
        self.assertIn('[Control.HasFocus(5032) | [String.IsEmpty(System.CurrentControlId) + '
                      'String.IsEqual(Window(home).Property(povil.focus),5032)]]', text)

    def test_a_picture_without_a_backdrop_becomes_a_soft_wash(self):
        home = ET.parse(XML / 'Home.xml').getroot()
        images = {c.get('description'): c for c in home.iter('control') if c.get('type') == 'image'}
        self.assertEqual(images['ambient wash: the small copy is made'].findtext('texture'), '$VAR[POVIL_HeroAmbient]')
        self.assertEqual(images['ambient wash jpg'].findtext('texture'), '$INFO[Window(home).Property(povil.blur)]')
        # Kodi keeps a picture with transparency (channel logos) as .png
        self.assertEqual(images['ambient wash png'].findtext('texture'), '$INFO[Window(home).Property(povil.blurpng)]')
        timers = ET.parse(XML / 'Timers.xml').getroot()
        timer = next(t for t in timers.iter('timer') if t.findtext('name') == 'povil_blur')
        self.assertIn('System.IdleTime(2)', timer.findtext('start'))
        self.assertIn('System.IdleTime(1)', images['ambient wash: the small copy is made'].findtext('visible'))
        self.assertEqual([n.text for n in timer.findall('onstart')],
                         ['SetProperty(povil.blur,$INFO[Control.GetLabel(9803)],home)',
                          'SetProperty(povil.blurpng,$INFO[Control.GetLabel(9804)],home)'])
        includes = (XML / 'Includes_POVIL_Home.xml').read_text(encoding='utf-8')
        self.assertIn('!System.HasActiveModalDialog', timer.findtext('start'), 'a dialog over the home reads no 9803')
        root = ET.fromstring('<r>%s</r>' % includes.split('<includes>', 1)[1].rsplit('</includes>', 1)[0])
        for name, art in (('POVIL_HeroAmbient', 'povil_blur'), ('POVIL_HeroAmbientFile', 'povil_blurfile'),
                          ('POVIL_HeroAmbientPng', 'povil_blurpng')):
            values = [(v.get('condition') or '', v.text or '') for v in root.find("variable[@name='%s']" % name)]
            self.assertTrue(any('ListItem.Art(%s)' % art in t for _c, t in values))
            self.assertFalse(any('Container(5032)' in t for _c, t in values), 'a landscape row has a backdrop of its own')
            # every focused row ends the variable -- with nothing when it wants no wash --
            # before the tabs' fallbacks (Reshet focused must not wash in Keshet's colours)
            stops = [i for i, (c, t) in enumerate(values) if not t and 'Control.HasFocus(' in c]
            fallback = next(i for i, (c, _t) in enumerate(values) if _t and c.startswith('String.IsEqual(Window(home).Property(povil.tab),'))
            for rid in (5031, 5032, 5033, 5041, 5042, 5011):
                with self.subTest(name=name, row=rid):
                    self.assertTrue(any('Control.HasFocus(%d)' % rid in values[i][0] and i < fallback for i in stops))

    def test_rows_retry_and_say_empty_only_when_the_retries_are_spent(self):
        home = ET.parse(XML / 'Home.xml').getroot()
        movies_btn = ET.fromstring(tab_include('movies').split('<definition>')[1].split('</definition>')[0])
        resets = [n for n in movies_btn.findall('onfocus') if 'povil.retry.5011' in (n.text or '')]
        self.assertEqual(len(resets), 1, 'choosing the tab again asks again')
        self.assertIn('String.IsEqual(Window(home).Property(povil.retry.5011),2)', resets[0].get('condition'))
        text = (XML / 'Home.xml').read_text(encoding='utf-8')
        empty = re.findall(r'<visible>([^<]*povil\.retry\.5011[^<]*)</visible>', text)
        self.assertTrue(empty)
        for cond in empty:
            self.assertNotIn('!!', cond)
        self.assertTrue(any('!Integer.IsGreater(Container(5011).NumItems,0) + !String.IsEqual(Window(home).Property(povil.retry.5011),2)' in c
                            for c in empty), 'the placeholder stays up while it retries')
        # (5011 is a slot of the films screen: "nothing here" is for the rows it shows that retry, $EXP[...] first)
        self.assertTrue(any('!String.IsEmpty(Window(home).Property(povil.tab.movies)) + String.IsEqual(Window(home).Property(povil.retry.5011),2)' in c
                            for c in empty), '"nothing here" only once the retries are spent')

    def test_the_player_buttons_reach_each_other(self):
        # Kodi links a grouplist's items by id: a gap without one ended the chain, and
        # left / right fell through to the video and seeked (field report: "only 10 seconds")
        osd = player_xml()
        groups = {gid: next(c for c in osd.iter('control') if c.get('id') == gid) for gid in ('7006', '7000', '7007')}
        ids = {}
        for gid, group in groups.items():
            self.assertEqual(group.get('type'), 'grouplist')
            children = [c for c in group if c.tag == 'control']
            self.assertTrue(all(c.get('id') for c in children), gid)
            ids[gid] = [c.get('id') for c in children if c.get('type') != 'image']
            # no key is left to fall through to the picture, and no end leads to the group itself (Kodi
            # would wrap the group round)
            for tag in ('onleft', 'onright', 'onup', 'ondown'):
                targets = [n.text for n in group.findall(tag)]
                self.assertTrue(targets, (gid, tag))
                self.assertIsNone(group.findall(tag)[-1].get('condition'), 'the last one always applies')
                self.assertNotIn(gid, targets)
        # (7013: the other players, gen_osd_styles.py -- the farthest from the middle)
        # (7028: the settings of the subtitles, 4.0.2: test_onyx_subtitle_settings.py)
        # (7027: channels -- 1.0.33 beside the subtitles while a channel played; 1.0.35 in the left group, films too)
        self.assertEqual(ids, {'7006': ['7013', '7027', '7010', '7011', '7012', '7028'], '7000': ['7002', '7003', '7004'],
                               '7007': ['7024', '7020', '7021', '7022', '7023', '7025', '7026']})
        # the owner: "the subtitles button closer": two presses from the main button
        self.assertEqual((ids['7000'].index('7004') - ids['7000'].index('7003')) + 1 + ids['7007'].index('7024'), 2)
        # the main button is in the middle of the screen
        middle = groups['7000']
        self.assertEqual(int(middle.findtext('left')) + int(middle.findtext('width')) // 2, 960)
        self.assertEqual(middle.findtext('align'), 'center')
        # each side leads to the button beside it in the next group that is on the screen
        self.assertEqual([n.text for n in groups['7006'].findall('onleft')], ['noop'])
        self.assertEqual([n.text for n in groups['7007'].findall('onright')], ['noop'])
        self.assertEqual([n.text for n in middle.findall('onleft')], ['7028', '7012'])
        self.assertEqual([n.text for n in middle.findall('onright')], ['7024', '7020', '7021', '7022'])
        self.assertEqual([n.text for n in groups['7006'].findall('onright')], ['7002', '7003', '7004', '7024', '7020', '7021', '7022'])
        self.assertEqual([n.text for n in groups['7007'].findall('onleft')], ['7004', '7003', '7002', '7028', '7012'])
        for tag, gid in (('onright', '7006'), ('onright', '7000'), ('onleft', '7007')):
            for node in groups[gid].findall(tag)[:-1]:
                self.assertTrue(node.get('condition'), 'a button that may be off the screen is a target only while it is on it')
        # at rest a glass chip, focused a gold disc; the main button a size above the others
        sizes = {c.get('id'): int(c.findtext('width')) for g in groups.values() for c in g if c.tag == 'control' and c.get('type') != 'image'}
        self.assertGreater(sizes.pop('7003'), max(sizes.values()))
        for group in groups.values():
            for c in group:
                if c.tag != 'control' or c.get('type') == 'image':
                    continue
                self.assertRegex(c.findtext('texturenofocus'), r'^povil/osd/\w+_(nf|hi)\.png$')
                self.assertRegex(c.findtext('texturefocus'), r'^povil/osd/\w+_fo\.png$')
                for texture in (c.findtext('texturenofocus'), c.findtext('texturefocus')):
                    self.assertTrue((ROOT / 'skin.povil.onyx/media' / texture).is_file(), texture)

    def test_the_timeline_takes_the_focus_and_seeks(self):
        # field report: "only 30-second jumps, no real seeking as in the other players"
        osd = player_xml()
        # The main controls sit below the Studio timeline and return to it with Down.
        for gid in ('7006', '7000', '7007'):
            row = next(c for c in osd.iter('control') if c.get('id') == gid)
            down = row.findall('ondown')
            self.assertEqual([(n.text, n.get('condition')) for n in down], [('7001', 'Player.SeekEnabled'), ('noop', None)])
            self.assertGreater(int(row.findtext('top')), 802 + 30)
            self.assertLessEqual(int(row.findtext('top')) + int(row.findtext('height')), 1080)
        stop = next(c for c in osd.iter('control') if c.get('id') == '7001')
        self.assertEqual((stop.findtext('onleft'), stop.findtext('onright'), stop.findtext('onup'), stop.findtext('ondown')),
                         ('StepBack', 'StepForward', '7000', 'noop'))
        self.assertLess(int(stop.findtext('left')), 0, 'off the picture: a finger on the timeline must reach the dot, not this stop')
        sliders = [c for c in osd.iter('control') if c.get('type') == 'slider']
        drag = [c for c in sliders if c.findtext('action') == 'seek']
        self.assertEqual(len(drag), 1)
        self.assertIsNone(drag[0].get('id'), 'no id: the keys never land on it')
        # a slider scales its dot by the bar picture's height: both use the same picture
        for c in sliders:
            self.assertEqual(c.findtext('texturesliderbar'), c.findtext('textureslidernib'))

    def test_the_picture_never_shows_two_players(self):
        # field report: after a skip, "another player" stayed above and below when the controls closed
        bar = (XML / 'DialogSeekBar.xml').read_text(encoding='utf-8')
        self.assertNotIn('UseExtInfo', bar)
        self.assertNotIn('<onload', bar)
        root = ET.fromstring(bar.encode('utf-8'))
        shown = [v.text for v in root.findall('visible')]
        self.assertIn('[Player.HasPerformedSeek(3) + !Skin.TimerIsRunning(povil_osd_closed)]', shown[0])
        self.assertNotIn('Player.SeekOffset', shown[0], 'Kodi keeps the last seek offset for good: it must not hold the bar up')
        self.assertIn('Window.IsActive(videoosd)', shown[1])
        self.assertTrue(shown[1].startswith('!['))
        self.assertIn('!Player.ShowInfo', shown[2])
        osd = player_xml()
        self.assertIn('Skin.TimerStart(povil_osd_closed)', [n.text for n in osd.findall('onunload')])
        timers = {t.findtext('name'): t for t in ET.parse(XML / 'Timers.xml').getroot().findall('timer')}
        self.assertIn('Skin.TimerElapsedSecs(povil_osd_closed),4', timers['povil_osd_closed'].findtext('stop'))
        self.assertEqual(timers['povil_pause'].findtext('start'), 'Player.Paused')
        self.assertNotIn('UseExtInfo', (XML / 'Home.xml').read_text(encoding='utf-8'))
        # The line of time: the same one while it stands still and with the controls open, so nothing jumps; a skip shows it at the bottom, under the picture.
        tops = {}
        for name in ('VideoOSD.xml', 'DialogSeekBar.xml', 'VideoFullScreen.xml'):
            root = player_xml() if name == 'VideoOSD.xml' else flat(ET.parse(XML / name).getroot())
            tops[name] = [c.findtext('top') for c in root.iter('control') if c.findtext('left') == '90' and [v.text for v in c.findall('visible')] == ['!String.IsEmpty(Player.Duration)']]
        self.assertEqual(tops, {'VideoOSD.xml': ['802'], 'DialogSeekBar.xml': ['926'], 'VideoFullScreen.xml': ['802']})

    def test_every_control_of_the_picture_window_has_an_id(self):
        # Kodi hides "control 0" of the fullscreen window (its view mode line), and a control with no id is control 0
        full = ET.parse(XML / 'VideoFullScreen.xml').getroot()
        controls = list(full.iter('control'))
        self.assertGreater(len(controls), 20)
        self.assertEqual([c.get('type') for c in controls if not c.get('id')], [])
        self.assertEqual([c.get('id') for c in controls if c.get('id') == '0'], ['0'])

    def test_the_info_button_closes_the_controls_at_once(self):
        # Kodi drops an action sent while a dialog's closing animation runs
        osd = player_xml()
        info = next(c for c in osd.iter('control') if c.get('id') == '7011')
        self.assertEqual([n.text for n in info.findall('onclick')], ['Dialog.Close(VideoOSD,true)', 'Action(Info)'])

    def test_a_tap_on_the_picture_closes_the_controls(self):
        # the owner, on a phone: "if I press the middle while the player is open, it should close"
        osd = player_xml()
        controls = list(osd.iter('control'))
        area = next(c for c in controls if c.get('id') == '7005')
        self.assertEqual(area.get('type'), 'button')
        self.assertEqual([n.text for n in area.findall('onclick')], ['Dialog.Close(VideoOSD)'])
        self.assertFalse(area.findtext('texturefocus') or area.findtext('texturenofocus'))
        # every button is drawn after it, so each takes its own taps
        at = controls.index(area)
        for c in controls:
            if c.get('type') in ('button', 'togglebutton', 'slider', 'grouplist') and c is not area:
                self.assertGreater(controls.index(c), at, c.get('id'))
        # between the title block and the controls' line (the pills, the focused button's name), clear of both
        top, height = int(area.findtext('top')), int(area.findtext('height'))
        self.assertGreaterEqual(top, 304)
        pills = next(c for c in controls if c.get('description') == 'what is playing')
        self.assertLessEqual(top + height, int(pills.findtext('top')))
        self.assertGreaterEqual(height, 320, 'the middle of the picture, between the two')
        self.assertLess(top, 540)
        self.assertGreater(top + height, 600, 'the middle of the screen is well inside it')
        # no key leads to it, and every arrow from it goes back to the buttons
        for c in controls:
            if c is not area:
                for tag in ('onup', 'ondown', 'onleft', 'onright'):
                    self.assertNotIn('7005', [n.text for n in c.findall(tag)], c.get('id'))
        for tag in ('onup', 'ondown', 'onleft', 'onright'):
            # the main buttons, or the right group (its sound button is always there) when a channel cannot pause
            self.assertEqual([(n.text, n.get('condition')) for n in area.findall(tag)],
                             [('7000', 'Player.PauseEnabled'), ('7007', None)])
        loads = [(n.text, n.get('condition')) for n in osd.findall('onload')]
        # (Onyx's own player only: the others open on their own buttons, gen_osd_styles.py)
        onyx = osd.find('controls').find("control[@description='the Onyx player']").findtext('visible')[len('Player.HasMedia + '):]
        self.assertIn(('SetFocus(7022)', onyx + ' + !Player.PauseEnabled + !Control.IsVisible(7024)'), loads)
        self.assertEqual(osd.findtext('defaultcontrol'), '7003')

    def test_kodi_settings_rows_show_their_switches_and_values(self):
        for name in ('SettingsCategory.xml', 'DialogSettings.xml', 'DialogAddonSettings.xml'):
            with self.subTest(name):
                root = ET.parse(XML / name).getroot()
                by_id = {c.get('id'): c for c in root.iter('control') if c.get('id')}
                for cid, kind in (('5', 'grouplist'), ('7', 'button'), ('8', 'radiobutton'), ('9', 'spincontrolex'),
                                  ('11', 'image'), ('12', 'edit'), ('13', 'sliderex'), ('14', 'label'), ('15', 'colorbutton')):
                    self.assertEqual(by_id[cid].get('type'), kind, cid)
                radio = by_id['8']
                for tag in ('textureradioonfocus', 'textureradioonnofocus', 'textureradioofffocus', 'textureradiooffnofocus'):
                    self.assertTrue((SKIN / 'media' / radio.findtext(tag)).is_file(), tag)
                self.assertNotEqual(radio.findtext('textureradioonnofocus'), radio.findtext('textureradiooffnofocus'),
                                    'Onyx drew nothing for a switch that is off')
                # Kodi draws a setting's value at the row's right end: every row keeps its name on the left
                for cid in ('7', '8', '9', '12', '13'):
                    self.assertEqual(by_id[cid].findtext('align'), 'left', cid)
        for name in ('SettingsCategory.xml', 'DialogAddonSettings.xml'):
            root = ET.parse(XML / name).getroot()
            by_id = {c.get('id'): c for c in root.iter('control') if c.get('id')}
            self.assertGreater(int(by_id['3'].findtext('left')), int(by_id['5'].findtext('left')) + int(by_id['5'].findtext('width')),
                               'the categories are on the right')
            self.assertEqual((by_id['5'].findtext('onright'), by_id['3'].findtext('onleft')), ('3', '5'))
            self.assertEqual(by_id['10'].findtext('align'), 'right')
        card = ET.parse(XML / 'DialogSettings.xml').getroot()
        buttons = next(c for c in card.iter('control') if c.get('id') == '9000')
        self.assertEqual([c.get('id') for c in buttons if c.tag == 'control'], ['30', '29', '28'], 'OK is the rightmost')

    def test_settings_home_tiles_reach_each_other(self):
        root = ET.parse(XML / 'Settings.xml').getroot()
        tiles = {c.get('id'): c for c in root.iter('control') if c.get('type') == 'button'}
        self.assertIn(root.findtext('defaultcontrol'), tiles)
        self.assertGreaterEqual(len(tiles), 13)
        reached = set()
        for tid, tile in tiles.items():
            for tag in ('onleft', 'onright', 'onup', 'ondown'):
                for move in tile.findall(tag):
                    self.assertIn(move.text, tiles, '%s %s' % (tid, tag))
                    reached.add(move.text)
        self.assertEqual(sorted(set(tiles) - reached), [], 'a tile no move leads to')
        first = tiles[root.findtext('defaultcontrol')]
        self.assertIsNone(first.find('onright'), 'the first tile is the rightmost')
        self.assertIsNotNone(first.find('onleft'))
        icons = set(re.findall(r'settings/[a-z]+\.png', (XML / 'Settings.xml').read_text(encoding='utf-8')))
        self.assertGreaterEqual(len(icons), 13)

    def test_system_information_is_readable_in_hebrew(self):
        # NotoMono has no Hebrew: every Hebrew letter of the system information lines was an empty box
        fonts = ET.parse(XML / 'Font.xml').getroot()
        for fontset in fonts.findall('fontset'):
            mono = fontset.find("font[name='Mono30']")
            self.assertNotIn('Mono', mono.findtext('filename'))

    def test_the_users_own_live_tv_has_a_chip_and_a_row(self):
        # field report: IPTV set up under another skin "disappeared" in Onyx
        home = ET.parse(XML / 'Home.xml').getroot()
        buttons = {c.findtext('label'): c for c in home.iter('control') if c.get('type') == 'button'}
        chip = buttons['IPTV שלי']
        self.assertEqual(chip.findtext('onclick'), 'ActivateWindow(TVChannels)')
        self.assertIn('+ [PVR.HasTVChannels | System.HasPVRAddon | System.HasAddon(pvr.iptvsimple)]', chip.findtext('visible'))
        self.assertEqual(buttons['מדריך שידורים'].findtext('onclick'), 'ActivateWindow(TVGuide)')
        includes = (XML / 'Includes_POVIL_Home.xml').read_text(encoding='utf-8')
        # asked again once Kodi has its channels (IPTV Simple loads them after the start)
        self.assertIn('plugin://plugin.program.kodipovilwizard/?mode=pvr_row&amp;p=$INFO[Window(home).Property(povil.pvr)]&amp;povil_rtl=1', includes)
        timers = ET.parse(XML / 'Timers.xml').getroot()
        timer = next(t for t in timers.iter('timer') if t.findtext('name') == 'povil_pvr')
        self.assertEqual(timer.findtext('onstart'), 'SetProperty(povil.pvr,1,home)')
        default = (ROOT / 'plugin.program.kodipovilwizard' / 'default.py').read_text(encoding='utf-8')
        self.assertIn("_query.get('mode') == 'pvr_row'", default)
        self.assertIn("_query.get('mode') == 'pvr_play'", default)

    def test_israeli_shows_get_the_details_the_wizard_fetches(self):
        # field report: no summary on Keshet 12, no backdrop on Keshet 12 / Kan 11 like Reshet's
        includes = (XML / 'Includes_POVIL_Home.xml').read_text(encoding='utf-8')
        root = ET.fromstring('<r>%s</r>' % includes.split('<includes>', 1)[1].rsplit('</includes>', 1)[0])
        def values(name):
            return [(v.get('condition') or '', v.text or '') for v in root.find("variable[@name='%s']" % name)]
        key = values('POVIL_HeroDetailsKey')
        wanted = {c.split('Container(')[1][:4] for c, t in key if t}
        self.assertEqual(wanted, {'5031', '5033'}, 'Keshet and Kan rows only')
        # an item that already carries its details (povil_rtl) asks for nothing
        self.assertTrue(all('String.IsEqual(Container(%s).ListItem.Art(fanart),Container(%s).ListItem.Art(thumb))' % ((c.split('Container(')[1][:4],) * 2) in c
                            for c, t in key if t))
        near = [t for c, t in values('POVIL_HeroDetailsNear') if t]
        self.assertIn('$INFO[Container(5031).ListItem(-2).FolderPath] $INFO[Container(5031).ListItem(-1).FolderPath] '
                      '$INFO[Container(5031).ListItem(1).FolderPath] $INFO[Container(5031).ListItem(2).FolderPath]', near)
        match = 'String.IsEqual(Control.GetLabel(9805),Window(home).Property(povil.details.for))'
        for name, field in (('POVIL_HeroFanart', 'fanart'), ('POVIL_HeroPlot', 'plot'), ('POVIL_HeroLogo', 'logo')):
            with self.subTest(name):
                start = 0 if field == 'logo' else 1
                if start:
                    self.assertIn('Skin.HasSetting(StudioPrivacy)', values(name)[0][0])
                first = values(name)[start:start+5]
                self.assertIn(match, first[0][0])
                self.assertEqual([t for _c, t in first], ['$INFO[Window(home).Property(povil.details.%s%s)]' % (slot, field)
                                                          for slot in ('', '1.', '2.', '3.', '4.')])
        for name in ('POVIL_HeroAmbient', 'POVIL_HeroAmbientFile', 'POVIL_HeroAmbientPng'):
            self.assertIn('Property(povil.tab),search', values(name)[0][0])
            first = values(name)[1]
            self.assertIn(match, first[0])
            self.assertEqual(first[1], '', 'a fetched picture is a real backdrop: no wash')
        timers = ET.parse(XML / 'Timers.xml').getroot()
        timer = next(t for t in timers.iter('timer') if t.findtext('name') == 'povil_details')
        self.assertEqual([n.text for n in timer.findall('onstart')],
                         ['SetProperty(povil.details.near,$ESCINFO[Control.GetLabel(9806)],home)',
                          'SetProperty(povil.details.key,$ESCINFO[Control.GetLabel(9805)],home)',
                          'RunPlugin(plugin://plugin.program.kodipovilwizard/?mode=hero_details)'])
        warm = next(t for t in timers.iter('timer') if t.findtext('name') == 'povil_details_warm')
        self.assertIn('String.IsEqual(Window(home).Property(povil.tab),israeli)', warm.findtext('start'))
        self.assertIn('RunPlugin(plugin://plugin.program.kodipovilwizard/?mode=hero_warm)', [n.text for n in warm.findall('onstart')])
        self.assertIn('System.IdleTime(1)', timer.findtext('start'))
        default = (ROOT / 'plugin.program.kodipovilwizard' / 'default.py').read_text(encoding='utf-8')
        self.assertIn("_query.get('mode') == 'hero_details'", default)

    def test_conditions_group_with_brackets(self):
        # Kodi groups a condition with [ ] only; "!(" splits it into broken parts
        for name in ('Home.xml', 'Includes_POVIL_Home.xml', 'View_POVIL.xml', 'Timers.xml', 'DialogKeyboard.xml'):
            with self.subTest(name):
                self.assertNotIn('!(', (XML / name).read_text(encoding='utf-8'))

    def test_validated_export_reproduces_the_skin(self):
        tmp = Path(tempfile.mkdtemp(prefix='povil-onyx-'))
        try:
            copy = tmp / SKIN.name
            subprocess.run([sys.executable, str(TOOLS / 'build.py'), str(copy)], check=True)
            def inventory(folder):
                return {p.relative_to(folder) for p in folder.rglob('*')
                        if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}
            self.assertEqual(inventory(copy), inventory(SKIN))
            for rel in inventory(SKIN):
                with self.subTest(rel):
                    self.assertEqual((copy / rel).read_bytes(), (SKIN / rel).read_bytes())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def _plugin_stub():
    calls = []
    mod = types.SimpleNamespace(
        SORT_METHOD_NONE=0, SORT_METHOD_UNSORTED=40, SORT_METHOD_LABEL=1, SORT_METHOD_EPISODE=24,
        addDirectoryItem=lambda handle, url, listitem, isFolder=False, totalItems=0: calls.append(('one', url)),
        addDirectoryItems=lambda handle, items, totalItems=0: calls.append(('many', [i[0] for i in items])),
        addSortMethod=lambda handle, sortMethod, *a, **k: calls.append(('sort', sortMethod)),
        endOfDirectory=lambda handle, succeeded=True, updateListing=False, cacheToDisc=True: calls.append(('end',)),
        setContent=lambda handle, content: calls.append(('content', content)))
    return mod, calls


class _Item:
    def __init__(self, label=''):
        self.props = {}
        self.art = {}
        self.label = label

    def getLabel(self):
        return self.label

    def getProperty(self, key):
        return self.props.get(key, '')

    def setProperty(self, key, value):
        self.props[key] = value

    def getArt(self, key):
        return self.art.get(key, '')

    def setArt(self, values):
        self.art.update(values)


class RtlPatchTests(unittest.TestCase):
    def _run(self, query, skin='skin.povil.onyx', window=10000, view='51', pov=True, umbrella=False, umbrella_db='',
             sort=None, plugin=None, content='movies', keep_module=False, home=None, labels=('', '', ''),
             pinned=None, argv0='plugin://plugin.video.pov/', builtins=None, thumbs=None, skin_version=''):
        if plugin is None:
            plugin, calls = _plugin_stub()
        else:
            plugin, calls = plugin
        home = {} if home is None else home
        home_window = types.SimpleNamespace(
            getProperty=lambda k: home.get(k, view if k.startswith('pov_view.') else ''),
            setProperty=home.__setitem__)
        fake = {'xbmcplugin': plugin,
                'xbmc': types.SimpleNamespace(getSkinDir=lambda: skin,
                                              getInfoLabel=lambda label: skin_version,
                                              executebuiltin=(builtins if builtins is not None else []).append),
                'xbmcgui': types.SimpleNamespace(getCurrentWindowId=lambda: window,
                                                 Window=lambda _id: home_window),
                'xbmcvfs': types.SimpleNamespace(translatePath=lambda _p: umbrella_db)}
        saved = {k: sys.modules.get(k) for k in fake}
        sys.modules.update(fake)
        sys.path.insert(0, str(PATCHES))
        argv = sys.argv
        try:
            if not keep_module:
                sys.modules.pop('povil_rtl', None)
            import povil_rtl
            sys.argv = [argv0, '1', query]
            povil_rtl.install(pov=pov and not umbrella, umbrella=umbrella)
            items = [_Item(label) for label in labels]
            for index, where in (pinned or {}).items():
                items[index].props['SpecialSort'] = where
            for index, thumb in (thumbs or {}).items():
                items[index].art['thumb'] = thumb
            if sort is not None:
                plugin.addSortMethod(1, sort)
            plugin.setContent(1, content)
            plugin.addDirectoryItems(1, [('a', items[0], False), ('b', items[1], False)])
            plugin.addDirectoryItem(1, 'c', items[2], True)
            plugin.endOfDirectory(1)
            return calls, items
        finally:
            sys.argv = argv
            sys.path.remove(str(PATCHES))
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v

    def test_flagged_home_row_is_reversed_and_marked(self):
        calls, items = self._run('?mode=build_movie_list&povil_rtl=1', skin='skin.fentastic')
        self.assertIn(('many', ['c', 'b', 'a']), calls)
        self.assertEqual(calls[-1], ('end',))
        self.assertTrue(all(i.props.get('povil_rtl') == '1' for i in items))

    def test_home_row_items_carry_their_picture_shrunk_by_kodi(self):
        thumb = 'https://raw.githubusercontent.com/Fishenzon/repo/master/plugin.video.idanplus/images/kan.jpg'
        logo = 'https://raw.githubusercontent.com/Fishenzon/repo/master/plugin.video.idanplus/images/88fm.png'
        _calls, items = self._run('?mode=1&povil_rtl=1', pov=False, thumbs={0: thumb, 2: logo},
                                  argv0='plugin://plugin.video.idanplus/')
        small = ('image://https%3A%2F%2Fraw.githubusercontent.com%2FFishenzon%2Frepo%2Fmaster%2Fplugin.video.idanplus'
                 '%2Fimages%2Fkan.jpg/transform?width=10')
        self.assertEqual(items[0].art['povil_blur'], small)
        self.assertTrue(items[0].art['povil_blurfile'].startswith('special://thumbnails/'))
        self.assertTrue(items[0].art['povil_blurfile'].endswith('.jpg'))
        self.assertEqual(items[0].art['povil_blurpng'], '', 'a JPEG is never kept as .png')
        self.assertEqual(items[2].art['povil_blurpng'], items[2].art['povil_blurfile'][:-4] + '.png')
        self.assertNotIn('povil_blur', items[1].art, 'no picture, nothing to shrink')
        _calls, items = self._run('?mode=1&povil_rtl=1', pov=False, thumbs={0: 'DefaultFolder.png'})
        self.assertNotIn('povil_blur', items[0].art, "a skin's own icon name is nothing to shrink")
        sys.path.insert(0, str(PATCHES))
        try:
            import povil_rtl
            # names Kodi itself gave these addresses in the QA Kodi's texture database
            self.assertEqual(povil_rtl._kodi_cache_file(
                'image://https%3A%2F%2Fraw.githubusercontent.com%2FFishenzon%2Frepo%2Fmaster%2Fplugin.video.idanplus'
                '%2Fimages%2Fkan.jpg%7Cverifypeer%3Dfalse/transform?width=10'), 'special://thumbnails/5/53019bca.jpg')
            self.assertEqual(povil_rtl._kodi_cache_file(thumb), 'special://thumbnails/8/8593df64.jpg')
        finally:
            sys.path.remove(str(PATCHES))
        _calls, items = self._run('?mode=build_movie_list', window=10025, view='51', thumbs={0: thumb})
        self.assertNotIn('povil_blur', items[0].art, 'full screen lists draw their own backdrop')

    def test_idan_rows_carry_the_details_fetched_before(self):
        tmp = Path(tempfile.mkdtemp(prefix='povil-enrich-'))
        try:
            keshet = 'plugin://plugin.video.idanplus/?name=x&url=https%253A%252F%252Fwww.mako.co.il%252Fa&mode=2&module=keshet'
            kan = 'plugin://plugin.video.idanplus/?name=y&url=https%253A%252F%252Fwww.kan.org.il%252Fcontent%252Fkan%252Fkan-11%252Fp-11486%252F&mode=7&module=kan'
            (tmp / 'index.json').write_text(json.dumps({keshet: {'plot': 'P', 'fanart': 'F', 'logo': 'L'}}), encoding='utf-8')
            (tmp / 'kan_wide.json').write_text(json.dumps({'ts': 0, 'ok': True, 'wide': {'11486': 'K'}}), encoding='utf-8')
            sys.modules['xbmcvfs'] = types.SimpleNamespace(translatePath=lambda _p: str(tmp) + '/')
            sys.path.insert(0, str(PATCHES))
            sys.modules.pop('povil_rtl', None)
            import povil_rtl

            class Tagged(_Item):
                def __init__(self, label=''):
                    super().__init__(label)
                    self.plot = ''

                def getVideoInfoTag(self):
                    return types.SimpleNamespace(setPlot=lambda p: setattr(self, 'plot', p))
            items = [(keshet, Tagged(), True), (kan, Tagged(), True), ('plugin://plugin.video.idanplus/?module=reshet', Tagged(), True)]
            povil_rtl._enrich(items)
            self.assertEqual((items[0][1].art, items[0][1].plot), ({'fanart': 'F', 'povil_logo': 'L'}, 'P'))
            self.assertEqual(items[1][1].art, {'fanart': 'K'})
            self.assertEqual(items[2][1].art, {})
        finally:
            sys.path.remove(str(PATCHES))
            sys.modules.pop('xbmcvfs', None)
            sys.modules.pop('povil_rtl', None)
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_pinned_next_page_keeps_its_end_in_a_name_sort(self):
        calls, items = self._run('?mode=1&povil_rtl=1', sort=1, pov=False,
                                 labels=('ג', 'Next page', 'א'), pinned={1: 'bottom'})
        self.assertIn(('many', ['b', 'a', 'c']), calls, 'next page last, then reversed: far left')

    def test_full_screen_pov_list_in_an_onyx_horizontal_view(self):
        calls, _items = self._run('?mode=build_movie_list', window=10025, view='51')
        self.assertIn(('many', ['c', 'b', 'a']), calls)

    def test_umbrella_lists_follow_its_views_for_onyx(self):
        import sqlite3
        tmp = Path(tempfile.mkdtemp(prefix='povil-umb-'))
        try:
            db = str(tmp / 'views.db')
            calls, _items = self._run('?action=movies&url=trending', window=10025, umbrella=True, umbrella_db=db)
            self.assertIn(('many', ['c', 'b', 'a']), calls, 'seeded view 51 for Onyx: reversed')
            con = sqlite3.connect(db)
            rows = dict(con.execute("SELECT view_type, view_id FROM views WHERE skin='skin.povil.onyx'").fetchall())
            self.assertEqual(rows, {'movies': '51', 'tvshows': '51', 'seasons': '51', 'episodes': '55'})
            con.execute("UPDATE views SET view_id='50' WHERE skin='skin.povil.onyx' AND view_type='movies'")
            con.commit(); con.close()
            calls, _items = self._run('?action=movies&url=trending', window=10025, umbrella=True, umbrella_db=db)
            self.assertNotIn(('many', ['c', 'b', 'a']), calls, "the user's own view is kept and not reversed")
            con = sqlite3.connect(db)
            self.assertEqual(con.execute("SELECT view_id FROM views WHERE skin='skin.povil.onyx' AND view_type='movies'").fetchone()[0], '50')
            con.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_umbrella_views_are_seeded_once_per_session(self):
        tmp = Path(tempfile.mkdtemp(prefix='povil-umb-'))
        try:
            db = tmp / 'views.db'
            home = {}
            self._run('?action=movies&url=trending', window=10025, umbrella=True, umbrella_db=str(db), home=home)
            self.assertTrue(db.exists())
            db.unlink()
            self._run('?action=movies&url=trending', window=10000, umbrella=True, umbrella_db=str(db), home=home)
            self.assertFalse(db.exists(), 'later requests in the same session leave the database alone')
            other = tmp / 'profile2'
            other.mkdir()
            self._run('?action=movies&url=trending', window=10000, umbrella=True,
                      umbrella_db=str(other / 'views.db'), home=home)
            self.assertTrue((other / 'views.db').exists(), "another profile's Umbrella gets its own views")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_umbrella_views_wait_for_umbrellas_folder(self):
        tmp = Path(tempfile.mkdtemp(prefix='povil-umb-'))
        try:
            db = tmp / 'missing' / 'views.db'
            home = {}
            self._run('?action=movies&url=trending', window=10025, umbrella=True, umbrella_db=str(db), home=home)
            self.assertEqual(home, {}, 'not marked before Umbrella has its data folder')
            db.parent.mkdir()
            self._run('?action=movies&url=trending', window=10025, umbrella=True, umbrella_db=str(db), home=home)
            self.assertTrue(db.exists())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_reused_interpreter_decides_for_each_request(self):
        # Idan Plus (and POV with fast navigation) keep xbmcplugin wrapped between requests
        stub = _plugin_stub()
        calls, _items = self._run('?mode=1&povil_rtl=1', skin='skin.fentastic', pov=False, plugin=stub)
        self.assertIn(('many', ['c', 'b', 'a']), calls)
        del calls[:]
        calls, items = self._run('?mode=1', skin='skin.fentastic', pov=False, plugin=stub, keep_module=True)
        self.assertIn(('many', ['a', 'b']), calls, 'a later plain request passes straight through')
        self.assertFalse(any(i.props for i in items))
        del calls[:]
        calls, _items = self._run('?mode=build_movie_list', window=10025, plugin=stub, keep_module=True)
        self.assertIn(('many', ['c', 'b', 'a']), calls, 'and the next Onyx full-screen list is reversed again')

    def test_pov_seasons_use_numeric_sort_outside_the_horizontal_views(self):
        for view in ('52', '54', '502'):
            with self.subTest(view=view):
                calls, items = self._run('?tmdb_id=456&mode=build_season_list',
                    content='seasons', window=10025, view=view, sort=40,
                    labels=('Season 1', 'Season 2', 'Season 10'))
                self.assertEqual([c for c in calls if c[0] == 'sort'], [('sort', 24)])
                self.assertIn(('many', ['a', 'b', 'c']), calls)
                self.assertFalse(any(i.props for i in items))

    def test_switch_from_saved_strip_to_list_keeps_numeric_season_sort(self):
        for view in ('51', '55'):
            for version in ('2.0.2', '2.0.3', '2.0.10'):
                calls, items = self._run('?mode=build_season_list&tmdb_id=456',
                    content='seasons', window=10025, view=view, sort=40, skin_version=version)
                enabled = version != '2.0.2'
                self.assertEqual([v[1] for v in calls if v[0] == 'sort'], [24 if enabled else 40])
                self.assertIn(('many', ['c', 'b', 'a']), calls)
                for item in items:
                    self.assertEqual(item.getProperty('povil_season_order'), '1' if enabled else '')
            timer = next(t for t in ET.parse(XML / 'Timers.xml').iter('timer')
                         if t.findtext('name') == 'povil_season_order_' + view)
            for condition in ('Container.Content(seasons)', 'Container.SortDirection(Ascending)',
                              'Control.IsVisible(' + view + ')', 'Property(povil_season_order)'):
                self.assertIn(condition, timer.findtext('start'))
            self.assertEqual(timer.findtext('onstart'), 'Container.SetSortDirection')

    def test_season_sort_keeps_widget_rtl_provider_sorts_and_other_skins(self):
        for opts, expected, reversed_list in (
                ({'view': '51'}, 40, True), ({'window': 10000}, 40, False),
                ({'sort': 3}, 3, False), ({'skin': 'skin.estuary'}, 40, False),
                ({'query': '?mode=build_season_list&povil_rtl=1'}, 40, True),
                ({'query': '?mode=choose_view'}, 40, False)):
            with self.subTest(opts=opts):
                args = dict(query='?mode=build_season_list', window=10025, content='seasons', view='502', sort=40)
                args.update(opts)
                calls, items = self._run(**args)
                self.assertEqual([c[1] for c in calls if c[0] == 'sort'], [expected])
                if args.get('skin') == 'skin.estuary':
                    self.assertIn(('many', ['a', 'b']), calls)
                    self.assertIn(('one', 'c'), calls)
                else:
                    self.assertIn(('many', list('cba' if reversed_list else 'abc')), calls)

    def test_season_episodes_start_on_episode_one(self):
        calls, items = self._run('?mode=build_episode_list', window=10025, view='55', sort=24, content='episodes')
        self.assertIn(('many', ['c', 'b', 'a']), calls)
        self.assertEqual([c[1] for c in calls if c[0] == 'sort'], [40], "the list's own order only: a saved sort cannot undo it")
        self.assertTrue(all(i.props.get('povil_rtl') == '1' for i in items))

    def test_episode_lists_follow_their_own_pov_view(self):
        # next episodes, in progress, calendars use view.episodes_lists (not set): no reversal
        calls, items = self._run('?mode=build_next_episode', window=10025, view='', content='episodes', sort=24)
        self.assertNotIn(('many', ['c', 'b', 'a']), calls)

    def test_a_list_sorted_another_way_keeps_its_order(self):
        calls, items = self._run('?mode=1&povil_rtl=1', sort=3, pov=False)   # by date
        self.assertNotIn(('many', ['c', 'b', 'a']), calls)
        self.assertFalse(any(i.props for i in items))
        self.assertIn(('sort', 3), calls)

    def test_a_name_sorted_list_starts_with_alef_on_the_right(self):
        # Idan Plus with its A-Z setting: the names sorted here, then reversed
        calls, items = self._run('?mode=1&povil_rtl=1', sort=1, pov=False,
                                 labels=('[B]פרק 10[/B]', 'בית', 'פרק 2'))
        self.assertIn(('many', ['a', 'c', 'b']), calls, 'reversed: פרק 10, פרק 2, בית')
        self.assertEqual([c[1] for c in calls if c[0] == 'sort'], [40], 'the reversed list only')
        self.assertTrue(all(i.props.get('povil_rtl') == '1' for i in items))

    def test_idan_plus_full_screen_lists_turn_right_to_left_in_view_51(self):
        views = []
        saved = sys.modules.get('pov_view_mode')
        sys.modules['pov_view_mode'] = types.SimpleNamespace(force_view=lambda view, content: views.append((view, content)))
        try:
            calls, items = self._run('?mode=2&module=kan', window=10025, pov=False, content='episodes',
                                     argv0='plugin://plugin.video.idanplus/')
        finally:
            if saved is None:
                sys.modules.pop('pov_view_mode', None)
            else:
                sys.modules['pov_view_mode'] = saved
        self.assertIn(('many', ['c', 'b', 'a']), calls)
        self.assertEqual(views, [('51', 'episodes')], 'view 51 once the list is on screen')
        self.assertNotIn(('content', 'tvshows'), calls, 'a list with playable items keeps its content')

    def test_other_requests_keep_their_order(self):
        for kwargs in ({'window': 10025, 'view': '50'}, {'window': 10000}, {'skin': 'skin.fentastic', 'window': 10025}):
            with self.subTest(kwargs):
                calls, items = self._run('?mode=build_movie_list', **kwargs)
                self.assertNotIn(('many', ['c', 'b', 'a']), calls)
                self.assertFalse(any(i.props for i in items))


class LogoLanguageTests(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(PATCHES))
        import pov_logo_lang
        self.mod = pov_logo_lang

    def tearDown(self):
        sys.path.remove(str(PATCHES))

    def test_hebrew_logo_preferred_and_marked(self):
        data = {'images': {'logos': [{'iso_639_1': 'en', 'file_path': '/en.png'},
                                     {'iso_639_1': 'he', 'file_path': '/he.png'}]}}
        self.assertEqual(self.mod.pick(data, 'he-IL', '/en.png'), '/he.png?lang=he')
        self.assertEqual(self.mod.pick({'images': {'logos': []}}, 'he', '/en.png'), '/en.png')
        self.assertEqual(self.mod.pick(data, 'en', '/en.png'), '/en.png')

    def test_logo_for_a_hebrew_screen(self):
        hebrew_title = chr(0x05E1) + chr(0x05E8) + chr(0x05D8)
        self.assertEqual(self.mod.for_ui({'title': hebrew_title}, 'https://x/he.png?lang=he'), 'https://x/he.png?lang=he')
        self.assertEqual(self.mod.for_ui({'title': hebrew_title}, 'https://x/en.png'), '')
        self.assertEqual(self.mod.for_ui({'title': 'FBI'}, 'https://x/en.png'), 'https://x/en.png')
        self.assertEqual(self.mod.for_ui({'title': 'FBI'}, ''), '')


class WizardRegistryTests(unittest.TestCase):
    def test_onyx_is_a_known_build_skin(self):
        self.assertIn("'skin.povil.onyx'", (LIBS / 'build_skin.py').read_text(encoding='utf-8').split('SKINS = ', 1)[1].split(NL)[0])
        self.assertIn("('skin.povil.onyx', 'Onyx')", (LIBS / 'build_profiles.py').read_text(encoding='utf-8'))
        self.assertIn("'skin.povil.onyx'", (LIBS / 'child_profiles.py').read_text(encoding='utf-8').split('SKINS = ', 1)[1].split(NL)[0])
        self.assertIn("'skin.povil.onyx'", (LIBS / 'addon_origins.py').read_text(encoding='utf-8'))
        wizard = (LIBS / 'wizard.py').read_text(encoding='utf-8')
        self.assertIn("': 'skin.povil.onyx'", wizard)
        self.assertIn("gotoskin != 'skin.povil.onyx' or ensure_onyx_installed()", wizard)
        updater = (LIBS / 'modular_updater.py').read_text(encoding='utf-8')
        self.assertIn("ON_DEMAND_SKINS = frozenset(('skin.povil.onyx',))", updater)
        self.assertIn("OPTIONAL_SKINS = frozenset()", updater)

    def test_rtl_patches_are_registered_first_in_their_entry_scripts(self):
        ns = {}
        exec((PATCHES / 'patches_config.py').read_text(encoding='utf-8'), ns)
        by_id = {p['id']: p for p in ns['PATCH_CONFIG']}
        self.assertEqual(by_id['pov_rtl_rows']['anchor'], "if __name__ == '__main__':")
        self.assertEqual(by_id['pov_rtl_rows']['action'], 'prepend_before')
        self.assertEqual(by_id['idanplus_rtl_rows']['anchor'], 'from sys import argv')
        self.assertEqual(by_id['idanplus_rtl_rows']['action'], 'append_after')
        self.assertEqual(by_id['umbrella_rtl_rows']['anchor'], 'from resources.lib.modules import router')
        for pid in ('pov_rtl_rows', 'idanplus_rtl_rows', 'umbrella_rtl_rows', 'pov_logo_language', 'pov_logo_for_ui'):
            compile(by_id[pid]['hook'], pid, 'exec')


NL = chr(10)

of_the_look_before(globals(),
                   'GeneratedXmlTests.test_a_picture_without_a_backdrop_becomes_a_soft_wash',
                   'GeneratedXmlTests.test_israeli_shows_get_the_details_the_wizard_fetches')


if __name__ == '__main__':
    unittest.main()
