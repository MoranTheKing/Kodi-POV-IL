"""The rows of the home are asked again without the stage going black (Wizard 0.5.120, Onyx 5.0.9): Kodi's own way makes the
home let go of all its pictures whose names can change; a word in the addresses of the rows does not."""
import re
import sys
import time
import types
import unittest
import zipfile
from html import unescape
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_pov_list_snapshot as saved          # noqa: E402

ROOT = HERE.parent
SKIN = ROOT / 'skin.povil.onyx'
LIBS = ROOT / 'plugin.program.kodipovilwizard/resources/libs'
POV = 'plugin://plugin.video.pov/'
SCAN = 'UpdateLibrary(video,special://skin/foo,false)'


def values(text):
    """{row: [(condition, address), ...]} of the skin's rows."""
    return {int(row): [(unescape(c or ''), unescape(a or '')) for c, a in
                       re.findall(r'<value(?: condition="([^"]*)")?(?:\s*/>|>(.*?)</value>)', body, re.S)]
            for row, body in re.findall(r'<variable name="POVIL_Path_(\d+)">(.*?)</variable>', text, re.S)}


def looks():
    """(name, the home, its includes) of the look the skin starts with and of the ones before it."""
    yield 'onyx5', *((SKIN / 'xml' / x).read_text('utf-8') for x in ('Home.xml', 'Includes_POVIL_Home.xml'))
    for pack in sorted((SKIN / 'looks').glob('*.zip')):
        with zipfile.ZipFile(pack) as z:
            yield pack.stem, *(z.read('xml/' + x).decode('utf-8') for x in ('Home.xml', 'Includes_POVIL_Home.xml'))


class Home:
    def __init__(self, **values):
        self.values = {k.replace('_', '.'): v for k, v in values.items()}

    def getProperty(self, name):
        return self.values.get(name, '')

    def setProperty(self, name, value):
        self.values[name] = value


class Asking(unittest.TestCase):
    def setUp(self):
        self.m = saved.beside('rows_again')
        self.builtins, self.skin = [], 'skin.povil.onyx'
        self.xbmc = types.SimpleNamespace(executebuiltin=self.builtins.append, getSkinDir=lambda: self.skin)

    def test_onyx_is_asked_through_its_addresses(self):
        home = Home(povil_rows_word='1')
        with mock.patch.object(self.m.time, 'time', side_effect=[100.5, 107.25]):
            self.assertEqual(self.m.ask(self.xbmc, home), 'word')
            first = home.getProperty('povil.rows.t')
            self.assertEqual(self.m.ask(self.xbmc, home), 'word')
        self.assertEqual((first, home.getProperty('povil.rows.t')), ('100.5', '107.25'), 'another address each time')
        self.assertEqual(self.builtins, [], 'no scan: the home would let go of its pictures')

    def test_everybody_else_as_before(self):
        for home, skin in ((Home(), 'skin.povil.onyx'),                      # Onyx up to 5.0.8, or its home has not opened yet
                           (Home(povil_rows_word='1'), 'skin.fentastic'),    # (the word of an Onyx that was open before it)
                           (None, 'skin.povil.onyx')):
            self.builtins.clear()
            self.skin = skin
            self.assertEqual(self.m.ask(self.xbmc, home), 'library')
            self.assertEqual(self.builtins, [SCAN], 'without a scan window (the third word): it stopped a trailer over the home')
            self.assertFalse(home and home.getProperty('povil.rows.t'))

    def test_a_home_that_does_not_answer(self):
        home = Home(povil_rows_word='1')
        home.setProperty = lambda *a: (_ for _ in ()).throw(KeyError('gone'))
        self.assertEqual(self.m.ask(self.xbmc, home), 'library')
        self.assertEqual(self.builtins, [SCAN])

    def test_nobody_of_ours_scans_by_himself(self):
        found = []
        for path in sorted(LIBS.rglob('*.py')):
            text = path.read_text('utf-8', errors='replace')
            if re.search(r'''executebuiltin\(\s*['"]UpdateLibrary\(video,special://skin/foo''', text):
                found.append(path.name)
        self.assertEqual(found, ['kodi_widget_refresh.py'], 'rows_again.ask() is the one place')
        for name in ('ratings.py', 'community_top.py', 'patches/pov_list_snapshot.py'):
            self.assertIn('rows_again.ask(xbmc, ', (LIBS / name).read_text('utf-8'))


class TheSkin(unittest.TestCase):
    TOKEN = '$INFO[Window(home).Property(povil.rows.t)]'

    def test_the_word_is_the_same_everywhere(self):
        self.assertEqual(saved.beside('rows_again').TOKEN, self.TOKEN)
        self.assertEqual(saved.beside('pov_list_snapshot').ROWS_TOKEN, self.TOKEN)

    def test_every_look_says_that_it_knows_the_word(self):
        for name, home, _ in looks():
            self.assertEqual(home.count('<onload>SetProperty(povil.rows.word,1,home)</onload>'), 1, name)

    def test_every_address_of_povs_carries_it_once(self):
        for name, _, includes in looks():
            asked = 0
            for row, all_of in values(includes).items():
                for condition, address in all_of:
                    of_pov = address.startswith(POV) or address.startswith('$INFO[Skin.String(POVILRow_') and 'povil_p=' in address
                    self.assertEqual(address.count(self.TOKEN), 1 if of_pov else 0, (name, row, address[:120]))
                    if of_pov:
                        asked += 1
                        self.assertIn('povil_rtl=1&povil_t=' + self.TOKEN, address)
                        # what follows "a second try" is not the list's name any more: that word stays the last one
                        self.assertRegex(address, r'povil_retry=\$INFO\[[^\]]*\]$' if 'povil_retry=' in address else r'.')
            self.assertGreater(asked, 300, name)

    def test_the_viewers_own_row_of_pov_is_never_without(self):
        """The first of a row's addresses that fits is the one that is asked: POV's own come before "any other add-on"."""
        _, _, includes = next(iter(looks()))
        for row, all_of in values(includes).items():
            for n, (condition, address) in enumerate(all_of):
                if address.startswith('$INFO[Skin.String(POVILRow_') and self.TOKEN not in address:
                    own = re.search(r'Skin\.String\((POVILRow_\w+_path)\)', address)[1]
                    before = [c for c, a in all_of[:n] if a.startswith('$INFO[Skin.String(%s)]' % own) and self.TOKEN in a]
                    self.assertEqual(len(before), 2, (row, address))
                    for c in before:
                        self.assertIn('String.StartsWith(Skin.String(%s),%s)' % (own, POV), c)

    def test_the_films_somebody_began_hear_that_a_film_has_ended(self):
        for name, _, includes in looks():
            rows = values(includes)
            for row in (5101, 5102, 5103):
                asked = [a for _, a in rows[row] if a.startswith(POV)]
                self.assertTrue(asked and all('povil_p=$INFO[Window(home).Property(povil.play.t)]' in a for a in asked), (name, row))


class TheSavedLists(saved.SnapshotTests):
    """The word only makes Kodi ask once more: for everybody else it is the same list."""
    WORDS = '&povil_rtl=1&povil_t='

    def setUp(self):
        super().setUp()
        self.query = self.QUERY + '&povil_rtl=1'

    def test_one_copy_for_every_word(self):
        name = lambda query: self.m._key([POV, '0', query], ['1'], ['x'])
        self.assertEqual(name(self.query), name(self.QUERY + self.WORDS))
        self.assertEqual(name(self.query), name(self.QUERY + self.WORDS + '1767.25'))
        self.assertEqual(name(self.query), name(self.QUERY + self.WORDS + '1767.25&povil_retry=1'))
        self.assertNotEqual(name(self.query), name(self.QUERY + '&povil_top=10' + self.WORDS))

    def test_the_other_tabs_are_still_prepared_ahead(self):
        found = self.m.skin_targets(str(SKIN))
        self.assertGreater(len(found), 60)
        self.assertFalse([a for a in found if '$' in a or '[' in a])
        rows, known = {self.m._asked([None, None, a]) for a in found}, 0
        for _, address in (x for all_of in values((SKIN / 'xml/Includes_POVIL_Home.xml').read_text('utf-8')).values() for x in all_of):
            plain = re.sub(r'(povil_(?:t|p|retry)=)\$INFO\[[^\]]*\]', r'\1', address)
            if plain.startswith(POV) and not re.search(r'[$,)]', plain):        # (the others are asked with something of the moment in them)
                self.assertIn(self.m._asked([None, None, plain[len(POV):]]), rows)
                known += 1
        self.assertGreater(known, 60)

    def test_the_first_row_is_known_under_any_word(self):
        with mock.patch.dict(sys.modules, {'pov_list_snapshot': self.m}):
            same = saved.beside('first_row')._same_list
            self.assertTrue(same([POV, self.QUERY + self.WORDS], [POV, self.query]), 'the lists the app brings, the last start before the update')
            self.assertTrue(same([POV, self.QUERY + self.WORDS + '1767.25'], [POV, self.QUERY + self.WORDS]))
            self.assertFalse(same([POV, self.QUERY + self.WORDS], [POV, self.QUERY + '&povil_top=10&povil_rtl=1']))
            self.assertFalse(same([POV, self.query], ['plugin://plugin.video.umbrella/', self.query]))
            self.assertFalse(same([POV, self.query], []))

    def test_rows_are_asked_through_the_word_when_a_list_has_changed(self):
        self.env.xbmc.getSkinDir = lambda: 'skin.povil.onyx'
        self.env.xbmc.Monitor = lambda: types.SimpleNamespace(waitForAbort=lambda seconds: False)
        kept = {'povil.rows.word': '1'}
        self.env.xbmcgui.Window = lambda n: types.SimpleNamespace(getProperty=lambda k: kept.get(k, ''), setProperty=kept.__setitem__,
                                                                  clearProperty=lambda k: kept.pop(k, None))
        self.env.builtins.clear()
        self.assertEqual(self.m._refresh_widgets(self.env.xbmc, 1.0, wait=None), 'widgets')
        self.assertEqual(self.env.builtins, [])
        self.assertTrue(kept['povil.rows.t'])


class IdanPlus(saved.IdanPlusTests):
    """Its rows carry no word: they hear only of Kodi's own way."""
    def test_its_rows_are_asked_again_where_povs_know_the_word(self):
        self.env.xbmc.getSkinDir = lambda: 'skin.povil.onyx'
        self.env.xbmc.Monitor = lambda: types.SimpleNamespace(waitForAbort=lambda seconds: False)
        kept = {'povil.rows.word': '1'}
        self.env.xbmcgui.Window = lambda n: types.SimpleNamespace(getProperty=lambda k: kept.get(k, ''), setProperty=kept.__setitem__,
                                                                  clearProperty=lambda k: kept.pop(k, None))
        self.call(self.VOD)
        self.age(7 * 3600)
        self.title = 'New'
        kept['povil.rows.refreshed'] = repr(time.time() + 60)         # POV's rows were asked through their word just now
        self.assertTrue(self.call(self.VOD))
        self.assertEqual(self.env.builtins, [SCAN])
        self.assertNotIn('povil.rows.t', kept)
        self.assertGreater(float(kept['povil.rows.scanned']), 0)


for _name in [n for n in dir(saved.IdanPlusTests) if n.startswith('test_')]:
    if _name not in IdanPlus.__dict__:
        setattr(IdanPlus, _name, None)
for _name in [n for n in dir(saved.SnapshotTests) if n.startswith('test_')]:       # (its helpers, not its tests)
    if _name not in TheSavedLists.__dict__:
        setattr(TheSavedLists, _name, None)
del _name


if __name__ == '__main__':
    unittest.main()
