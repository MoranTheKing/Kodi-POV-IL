"""Who is watching: the first screen of all. The Wizard writes it into the skin at every start; since 0.5.104 it takes the skin's own drawing
(resources/login/ProfileLogin.xml). Kodi's own list 52 loads the profile and asks for its code, so the list must be there whatever else is drawn."""
import os
import re
import shutil
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from onyx_looks import holds, opened, picture

ROOT = Path(__file__).resolve().parents[1]
SKIN = ROOT / 'skin.povil.onyx'
DRAWN = SKIN / 'resources/login/ProfileLogin.xml'
WIZARD = ROOT / 'plugin.program.kodipovilwizard'
WARM = 'RunScript(special://skin/scripts/wake12.py,login_warm.py)'          # (the script that is awake for the home from here on reads them: test_onyx_start)
THINGS = ('crown', 'moon', 'favourites', 'star', 'reel', 'home', 'movies', 'kids')


def picker():
    return ET.parse(DRAWN).getroot()


def someone(place, name, picture=''):
    """Everything Kodi would call true of this profile, in the list's own rows and beside it."""
    true = set()
    for item, at in (('ListItem.', 'ListItem.CurrentItem'), ('Container(52).ListItem.', 'Container(52).CurrentItem')):
        true.add('Integer.IsEqual(%s,%d)' % (at, place))
        true |= {'Integer.IsGreater(%s,%d)' % (at, n) for n in range(place)}
        true |= {'String.Contains(%sLabel,%s)' % (item, word) for word in ('ילד', 'kid', 'child') if word in name.lower()}
        true.add('String.IsEmpty(%sThumb)' % item if not picture else 'String.Contains(%sThumb,%s)' % (item, picture))
    return true


def shown(root, true):
    """The golden things that are to be seen under this control, by the picture each is made of."""
    seen = []

    def walk(control):
        if all(holds(v.text, true) for v in control.findall('visible')):
            name = picture(control.findtext('texture'))
            thing = re.match(r'povil/five/t/([a-z]+)_[bs]\.png$', name)
            thing = thing[1] if thing else 'picture' if 'ListItem.Thumb' in name else None
            if thing and thing not in seen:          # (it stands there, and its shine lies on the floor)
                seen.append(thing)
            for child in control.findall('control'):
                walk(child)
    for control in root.findall('control') or root.find('controls').findall('control'):
        walk(control)
    return seen


class Picker(unittest.TestCase):
    def test_kodis_own_list_does_the_work(self):
        root = picker()
        self.assertEqual(root.tag, 'window')
        self.assertEqual([a.text for a in root.findall('onload')], [WARM], 'the files of a profile are read while the viewer chooses')
        first = root.find('defaultcontrol')
        self.assertEqual((first.text, first.get('always')), ('52', 'true'))
        found = [c for c in root.iter('control') if c.get('id') == '52']
        self.assertEqual([c.get('type') for c in found], ['fixedlist'])
        self.assertEqual(found[0].findall('content') + found[0].findall('visible') + found[0].findall('onclick'), [], 'Kodi fills it, shows it and answers OK itself')
        for up in root.iter('control'):
            if found[0] in up.findall('control'):
                self.assertEqual((up.get('type'), up.findall('visible')), ('group', []))
        out = next(c for c in root.iter('control') if c.get('id') == '11')
        self.assertEqual((out.findtext('onclick'), out.findtext('onup'), found[0].findtext('ondown')), ('ActivateWindow(shutdownmenu)', '52', '11'))

    def test_nobody_reads_that_they_were_never_here(self):
        """Kodi writes under a profile when somebody was there last; under one that has just been made it says "never logged in"."""
        said = [c for c in picker().iter('control') if (c.findtext('label') or '') == '$INFO[Container(52).ListItem.Label2]']
        self.assertEqual([[v.text for v in c.findall('visible')] for c in said], [['!String.IsEqual(Container(52).ListItem.Label2,$LOCALIZE[20113])']])

    def test_every_profile_has_exactly_one_thing(self):
        root = picker()
        rows = next(c for c in root.iter('control') if c.get('id') == '52')
        beside, front = rows.find('itemlayout'), rows.find('focusedlayout')
        for place in range(1, 41):
            for name, picture in (('דנה', ''), ('דנה', 'DefaultUser.png'), ('הילדים', ''), ('Kids', 'DefaultUser.png'), ('נועם', 'me.jpg'), ('ילדים', 'me.jpg')):
                own = picture == 'me.jpg'
                thing = 'picture' if own else 'kids' if name != 'דנה' else THINGS[(place - 1) % 7] if place < 29 else 'crown'
                self.assertEqual(shown(beside, someone(place, name, picture)), [thing], (place, name, picture))
                self.assertEqual(shown(front, someone(place, name, picture)), [thing], (place, name, picture))
        self.assertEqual(shown(beside, someone(1, '', '')), ['crown'], 'a profile without a name')

    def test_it_needs_nothing_that_is_not_there_yet(self):
        """No script of the skin runs before somebody is chosen: whatever the window shows is Kodi's own, and the viewer's switch for quiet pictures."""
        text = DRAWN.read_text(encoding='utf-8')
        self.assertEqual(set(re.findall(r'Property\(([\w.]+)\)', text)), {'studio.eco', 'inf.none', 'inf.early'})
        for what in picker().iter('visible'):          # (somebody is awake for this screen: inf.early. The two birds come then, and nothing else asks for it)
            if 'inf.early' in (what.text or ''):
                self.assertEqual(what.text, '!String.IsEmpty(Window(home).Property(inf.early))')
        self.assertEqual(set(re.findall(r'\$(?:EXP|PARAM)\[', text)) | set(re.findall(r'<include', text)), set())
        names = {'POVILWho': 'ListItem', 'POVILWhoBefore': 'ListItemNoWrap(-1)', 'POVILWhoAfter': 'ListItemNoWrap(1)'}
        self.assertEqual(set(re.findall(r'\$VAR\[(\w+)', text)), set(names))
        self.assertNotRegex(text, r'\$INFO\[Container\(52\)\.ListItem(?:NoWrap\(-?1\))?\.Label\]', 'a name nobody gave would show in English')
        kept = {v.get('name'): v for v in ET.parse(SKIN / 'xml/Includes_Variables.xml').getroot().iter('variable')}
        for name, who in names.items():          # Kodi's own name for whoever gave none, and the name itself for everybody else
            label = 'Container(52).%s.Label' % who
            self.assertEqual([(v.get('condition'), v.text) for v in kept[name]], [('String.IsEqual(%s,Master user)' % label, 'הפרופיל הראשי'), (None, '$INFO[%s]' % label)])
        fonts = {f.findtext('name') for f in ET.parse(SKIN / 'xml/Font.xml').getroot().iter('font')}
        self.assertEqual({f.text for f in picker().iter('font')} - fonts, set())
        for at in ('texture', 'texturefocus', 'texturenofocus', 'bordertexture'):
            for one in picker().iter(at):
                for name in (picture(one.text), one.get('diffuse') or ''):
                    if name and not name.startswith('$'):
                        self.assertTrue((SKIN / 'media' / name).is_file(), name)

    def test_the_older_looks_have_the_wizards_own(self):
        older = opened('onyx3')
        self.assertEqual((older / 'resources/login/ProfileLogin.xml').read_bytes(), b'', 'an empty drawing is passed over')
        self.assertIsNotNone(ET.parse(older / 'xml/LoginScreen.xml').getroot().find(".//control[@id='52']"))
        self.assertEqual((SKIN / 'xml/LoginScreen.xml').read_bytes(), DRAWN.read_bytes(), 'what stands there until the Wizard has been')

    def test_the_wizard_takes_it(self):
        source = (WIZARD / 'resources/libs/build_profiles.py').read_text(encoding='utf-8')
        if "'login', 'ProfileLogin.xml'" not in source:
            self.skipTest('a Wizard before 0.5.104 draws its own')
        code = source[source.index('def install_login_design'):]
        code = code[:code.index('\n\n\ndef ')]
        addon = types.SimpleNamespace(getAddonInfo=lambda what: str(WIZARD))
        space = dict(os=os, ET=ET, WIZARD='', xbmcaddon=types.SimpleNamespace(Addon=lambda ident: addon))
        exec(compile(code, 'build_profiles.py', 'exec'), space)
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / 'skin.povil.onyx'
            (home / 'xml').mkdir(parents=True)
            shutil.copytree(DRAWN.parent, home / 'resources/login')
            there = home / 'xml/LoginScreen.xml'
            shutil.copy(SKIN / 'xml/LoginScreen.xml', there)
            self.assertFalse(space['install_login_design'](str(there)), 'nothing to write at a start')
            there.write_bytes((WIZARD / 'resources/skins/Default/1080i/ProfileLogin.xml').read_bytes())
            with mock.patch.dict('sys.modules', {'resources.libs': types.SimpleNamespace(child_profiles=None)}):
                self.assertTrue(space['install_login_design'](str(there)))
            self.assertEqual(ET.tostring(ET.parse(there).getroot()), ET.tostring(picker()))


if __name__ == '__main__':
    unittest.main()
