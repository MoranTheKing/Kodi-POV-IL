"""The two windows of subtitles in the look of the stage. MoranSubs' own list is a guest: look60.py puts it into that add-on's
folder for this skin, and only while everything in it is still what the add-on fills. Kodi's own search window is the skin's,
and MoranSubs changes it on every device at each start when it finds certain lines in it: here there must be none.
"""
import importlib.util
import re
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import povil_place_for_tests

from onyx_looks import opened

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / 'skin.povil.onyx'
ADDON = ROOT / 'service.subtitles.kodipovilai'
NAME = 'script.moransubs.chooser.xml'
OURS = SKIN / 'resources/guests/service.subtitles.kodipovilai' / NAME
THEIRS = ADDON / 'resources/skins/Default/1080i' / NAME
DRIVER = ADDON / 'resources/lib/subs_chooser.py'
bytecode = mock.patch.object(sys, 'dont_write_bytecode', True)


def setUpModule():
    bytecode.start()


def tearDownModule():
    bytecode.stop()


def text(path):
    return path.read_text(encoding='utf-8')


def switch(home):
    """look60.py with the add-ons folder that is given."""
    xbmc = types.SimpleNamespace(log=mock.Mock(), LOGWARNING=2, getInfoLabel=lambda label: '')
    xbmcvfs = types.SimpleNamespace(translatePath=lambda path: path.replace('special://home/', str(home) + '/'))
    with mock.patch.dict(sys.modules, xbmc=xbmc, xbmcgui=mock.MagicMock(), xbmcvfs=xbmcvfs, ask62=types.ModuleType('ask62'), povil_place=povil_place_for_tests.place()):
        spec = importlib.util.spec_from_file_location('look60_subtitles', SKIN / 'scripts/look60.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


class TheListOfTheAddon(unittest.TestCase):
    def test_everything_in_it_is_filled_by_the_add_on(self):
        look = switch('')
        self.assertTrue(look.fits(str(OURS), str(THEIRS), text(DRIVER)))
        window = ET.parse(OURS).getroot()
        self.assertEqual(('dialog', '100'), (window.get('type'), window.findtext('defaultcontrol')))
        kinds = {c.get('id'): c.get('type') for c in window.iter('control') if c.get('id')}
        self.assertEqual(('list', 'button', 'button'), tuple(kinds[i] for i in ('100', '201', '202')))
        # the add-on knows from this one that its window is gone
        self.assertEqual([e.text for e in ET.parse(THEIRS).getroot().findall('onunload')], [e.text for e in window.findall('onunload')])

    def test_a_window_that_the_add_on_has_changed_is_left_alone(self):
        look = switch('')
        with tempfile.TemporaryDirectory() as folder:
            theirs = Path(folder) / NAME
            for new, code in ((text(THEIRS).replace('id="201"', 'id="203"'), text(DRIVER).replace('controlId == 201', 'controlId == 203')),
                              (text(THEIRS).replace('subs.count', 'subs.total'), text(DRIVER).replace('subs.count', 'subs.total')),
                              (text(THEIRS).replace('<!-- Header -->', '<control type="button" id="204"/>'), text(DRIVER).replace('controlId == 202', 'controlId == 204'))):
                self.assertNotEqual((text(THEIRS), text(DRIVER)), (new, code))
                theirs.write_text(new, encoding='utf-8')
                self.assertFalse(look.fits(str(OURS), str(theirs), code))

    def test_it_knows_every_colour_that_the_add_on_gives_a_row(self):
        """The colour is all there is to tell the kind of a row by: the one that is on now, a good match, another language."""
        code = text(DRIVER)
        classify = code[code.index('def _classify('):code.index('def _deliver_pick(')]
        given = set(re.findall(r"col = '(F[0-9A-F]{7})'", classify)) - {'FFFFFFFF'}
        self.assertEqual(5, len(given))
        asked = set(re.findall(r'String\.Contains\(ListItem\.Label,(F[0-9A-F]{7})\)', text(OURS)))
        self.assertEqual(given, asked)
        now = re.search(r"if current:\s*col = '(\w+)'", classify).group(1)
        self.assertIn('<visible>String.Contains(ListItem.Label,%s)</visible>' % now, text(OURS))

    def test_a_line_of_words_alone_is_not_drawn_as_a_subtitle(self):
        rows = ET.parse(OURS).getroot().find('.//control[@id="100"]')
        for kind in ('itemlayout', 'focusedlayout'):
            real = '[!String.IsEmpty(ListItem.Property(pct)) | !String.IsEmpty(ListItem.Art(thumb))]'
            seen = [c.findtext('visible') for c in rows.find(kind).iter('control') if c.findtext('visible') in (real, '!' + real)]
            self.assertEqual([real, '!' + real], seen)

    def test_it_comes_with_the_look_and_goes_with_it(self):
        self.assertTrue(DRIVER.is_file() and not (ADDON / 'resources/lib/windows').exists())     # its code is not where the other two add-ons keep theirs
        with tempfile.TemporaryDirectory() as folder:
            addon = Path(folder) / 'addons/service.subtitles.kodipovilai/resources'
            for path, source in (('skins/Default/1080i/' + NAME, THEIRS), ('lib/subs_chooser.py', DRIVER)):
                (addon / path).parent.mkdir(parents=True)
                (addon / path).write_bytes(source.read_bytes())
            look, put = switch(folder), addon / 'skins/skin.povil.onyx/xml' / NAME
            look.guests(str(SKIN), True)
            self.assertEqual(OURS.read_bytes(), put.read_bytes())
            before = opened('onyx3') / OURS.relative_to(SKIN)
            self.assertEqual(b'', before.read_bytes())            # an older look has none: an empty one is never put in, and takes ours out
            older = Path(folder) / 'skin'
            (older / OURS.relative_to(SKIN)).parent.mkdir(parents=True)
            (older / OURS.relative_to(SKIN)).write_bytes(before.read_bytes())
            look.guests(str(older), True)
            self.assertFalse(put.exists())
            look.guests(str(SKIN), True)
            look.guests(str(SKIN), False)
            self.assertFalse(put.exists())
            self.assertEqual(THEIRS.read_bytes(), (addon / 'skins/Default/1080i' / NAME).read_bytes())

    def test_an_update_of_the_add_on_is_noticed(self):
        timer = next(t for t in ET.parse(SKIN / 'xml/Timers.xml').getroot().iter('timer') if t.findtext('name') == 'living_guests')
        for part in ('start', 'stop'):
            self.assertIn('!String.IsEqual(Window(home).Property(living.guests.subs),System.AddonVersion(service.subtitles.kodipovilai))', timer.findtext(part))
        self.assertIn("('subs', 'service.subtitles.kodipovilai')", text(SKIN / 'scripts/look60.py'))


class KodisOwnSearch(unittest.TestCase):
    WINDOW = SKIN / 'xml/DialogSubtitles.xml'

    def test_what_kodi_fills_is_there(self):
        kinds = {c.get('id'): c.get('type') for c in ET.parse(self.WINDOW).getroot().iter('control') if c.get('id')}
        self.assertEqual({'100': 'label', '110': 'image', '120': 'list', '130': 'label', '140': 'label', '150': 'list', '160': 'button'},
                         {i: kinds.get(i) for i in ('100', '110', '120', '130', '140', '150', '160')})
        hint = ET.parse(self.WINDOW).getroot().find('.//control[@id="130"]')
        self.assertIsNone(hint.find('visible'))                  # Kodi itself shows and hides it

    def test_a_remote_reaches_everything(self):
        window = ET.parse(self.WINDOW).getroot()
        go = {c.get('id'): {k: c.findtext(k) for k in ('onleft', 'onright', 'onup', 'ondown')} for c in window.iter('control') if c.get('id') in ('120', '150', '160')}
        self.assertEqual({'120': {'onleft': '150', 'onright': '150', 'onup': '120', 'ondown': '120'},
                          '150': {'onleft': '120', 'onright': '120', 'onup': '160', 'ondown': '160'},
                          '160': {'onleft': '120', 'onright': '120', 'onup': '150', 'ondown': '150'}}, go)

    def test_the_subtitles_add_on_finds_nothing_to_change_in_it(self):
        """At each start it writes its own lines into the window of any skin that shows Player.Filename, and makes rows higher that show Label2 a certain way."""
        with tempfile.TemporaryDirectory() as folder:
            place = Path(folder) / 'addons/skin.povil.onyx/xml/DialogSubtitles.xml'
            place.parent.mkdir(parents=True)
            place.write_bytes(self.WINDOW.read_bytes())
            xbmc = types.SimpleNamespace(getSkinDir=lambda: 'skin.povil.onyx')
            xbmcvfs = types.SimpleNamespace(translatePath=lambda path: path.replace('special://home/', folder + '/'))
            for name in ('skin_dialog_subtitles_patcher', 'skin_dialog_subtitles_row_patcher'):
                lib = types.ModuleType('onyx_subtitles_lib')
                lib.kodi_utils, lib.__path__ = mock.Mock(), []
                with mock.patch.dict(sys.modules, {'xbmc': xbmc, 'xbmcvfs': xbmcvfs, 'resources': types.ModuleType('resources'), 'resources.lib': lib,
                                                   'onyx_subtitles_lib': lib, 'onyx_subtitles_lib.kodi_utils': lib.kodi_utils}):
                    spec = importlib.util.spec_from_file_location('onyx_subtitles_lib.' + name, ADDON / 'resources/lib' / (name + '.py'))
                    module = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(module)
                self.assertEqual('no_target', module.ensure_patched(), name)
            self.assertEqual(self.WINDOW.read_bytes(), place.read_bytes())
        names = {v.get('name'): v for v in ET.parse(SKIN / 'xml/Includes_POVIL_Home.xml').getroot().iter('variable')}
        self.assertEqual(['$INFO[Window(home).Property(subs.player_filename)]', '$INFO[Player.Filename]'], [e.text for e in names['DeepFile']])
        self.assertIn('$VAR[DeepFile]', text(self.WINDOW))

    def test_a_language_is_called_by_its_name(self):
        names = {v.get('name'): v for v in ET.parse(SKIN / 'xml/Includes_POVIL_Home.xml').getroot().iter('variable')}
        said = {re.search(r',([\w-]+)\)$', e.get('condition')).group(1): e.text for e in names['SubsLang'] if e.get('condition')}
        known = dict(re.findall(r"'(\w\w)': [\"']([^\"']+)[\"']", re.search(r'_LANG_HE = \{(.*?)\n\}', text(DRIVER), re.S).group(1)))
        known["cs"] = "צ'כית"
        self.assertGreater(len(known), 20)
        self.assertEqual(known, {k: said.get(k) for k in known})
        self.assertEqual('עברית', said['he'])
        self.assertEqual('$INFO[ListItem.Label]', names['SubsLang'][-1].text)


class BothOfThem(unittest.TestCase):
    def test_the_words_and_the_film(self):
        for path in (OURS, KodisOwnSearch.WINDOW):
            window = ET.parse(path).getroot()
            labels = {c.get('id'): c.findtext('label') for c in window.iter('control') if c.get('id') in ('871011', '871990')}
            self.assertEqual({'871011': 'film\u00a68894\u00a6see\u00a6$VAR[DeepPausedName]\u00a6$VAR[DeepPaused]\u00a6$VAR[SubsPoster]', '871990': '$VAR[DeepPausedName]\u00a6$VAR[DeepPaused]'}, labels, path.name)
            self.assertNotIn('System.IdleTime(', re.sub(r'!System\.IdleTime\((?:40|90)\)', '', text(path)))
            for c in window.iter('control'):                        # what a rest of the text cannot be read in is not left to chance
                if c.get('type') == 'textbox' and c.get('id') is None:
                    self.assertIsNotNone(c.find('autoscroll'), ET.tostring(c, encoding='unicode')[:200])


if __name__ == '__main__':
    unittest.main()
