# -*- coding: utf-8 -*-
"""An episode that has not come out yet tells its day (a viewer missed it, 26 December 2026), on every screen where one can stand on it: the home, the arc of episodes, the tower of seasons.
And the older looks know nothing of night mode, so what it lifted is put back there as well."""
import datetime
import importlib
import io
import re
import sys
import types
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest import mock

SKIN = Path(__file__).resolve().parents[1] / 'skin.povil.onyx'
SOON, DAY, NOT = 'Property(pov_unaired)', 'Premiered', 'עוד אין תאריך'


def texts(name):
    """Every (condition, text) of a file of the skin: the values of its variables and its labels."""
    r = ET.parse(SKIN / 'xml' / name).getroot()
    return [(v.get('condition') or '', v.text or '') for v in r.iter('value')] + [('', l.text or '') for l in r.iter('label')]


class Later(unittest.TestCase):
    def test_the_home(self):
        there = [(c, t) for f in (SKIN / 'xml').glob('*.xml') for c, t in texts(f.name) if SOON in c]
        dated = [(c, t) for c, t in there if DAY in t]
        self.assertGreater(len(dated), 8)
        for c, t in dated:
            self.assertIn('יוצא ב', t)
            self.assertIn('!String.IsEmpty(', c, 'no day, no "comes out on"')
        self.assertTrue(any(NOT in t for _, t in there), 'nobody has said when')

    def test_the_arc_of_episodes_and_the_tower_of_seasons(self):
        r = {}
        for f in (SKIN / 'xml').glob('*.xml'):
            for v in ET.parse(f).getroot().iter('variable'):
                r.setdefault(v.get('name'), [(x.get('condition') or '', x.text or '') for x in v.iter('value')])
        values = r['EF5ewhen']
        self.assertTrue(any('יוצא ב' in t and DAY in t for _, t in values))
        self.assertTrue(any(NOT in t for _, t in values))
        # (the season's day is told by season23.py; what POV's own list of seasons says is the evening in America, one day too early)
        tower = r['SF5sday']
        self.assertIn('onyx41.start)', tower[0][1])
        for sign in ('onyx.series', 'UniqueID(tmdb)', 'onyx41.startof', 'ListItem.Season'):
            self.assertIn(sign, tower[0][0], 'of this very series and this very season')
        self.assertEqual([t for _, t in tower[1:]], ['עוד לא התחילה', NOT])
        self.assertFalse([t for n in ('SF5sday', 'SF5stot') for _, t in r[n] if DAY in t])
        first = [c for c, t in r['EF5ewhen'] if 'יוצא ב' in t][0]
        for sign in (SOON, 'COLOR cyan'):          # (the lists of a season know no property: POV writes the name of such an episode in blue)
            self.assertIn(sign, first)

    def test_the_season_and_its_first_episode_have_the_same_day(self):
        today, date = datetime.date(2026, 12, 26), datetime.date
        add = types.ModuleType('xbmcaddon')
        add.Addon = lambda i: types.SimpleNamespace(getSetting=lambda k: self.hours)
        with mock.patch.dict(sys.modules, xbmcaddon=add), mock.patch.object(sys, 'path', [str(SKIN / 'scripts')] + sys.path), \
                mock.patch.object(sys, 'dont_write_bytecode', True):          # (nothing may stay in the skin's folder)
            self.forget('season23', 'out5')
            season = importlib.import_module('season23')

            def info(networks, *days):
                extra = {} if networks is None else {'povil_networks': networks}
                return {'extra_info': extra, 'season_data': [{'season_number': n, 'air_date': d, 'episode_count': 8} for n, d in days]}
            for hours, networks, raw, says in (
                    ('0', [49], '2026-12-30', 'מתחילה ביום חמישי'), ('0', [213], '2026-12-30', 'מתחילה ביום רביעי'), ('0', [49, 213], '2026-12-30', 'מתחילה ביום חמישי'),
                    ('0', None, '2026-12-30', 'מתחילה ביום חמישי'), ('', [49], '2026-12-26', 'מתחילה מחר'), ('0', [213], '2026-12-26', 'מתחילה היום'), ('0', [49], '2026-12-25', 'מתחילה היום'), ('0', [213], '2026-12-25', ''), ('0', [49], '2026-12-24', ''),
                    ('-7', [49], '2026-12-30', 'מתחילה ביום רביעי'), ('0', [213], '2027-02-14', 'מתחילה ב־14 בפברואר 2027'), ('0', [213], '', ''), ('0', [213], None, '')):
                self.hours = hours
                season.out5.HOURS.clear()
                with self.subTest(hours=hours, networks=networks, raw=raw):
                    got = season.begins(info(networks, (0, '2026-12-28'), (1, '2020-01-01'), (2, raw)), today)
                    self.assertEqual(got, ('2', says) if says else ('', ''))
            self.hours = '0'
            season.out5.HOURS.clear()
            opened = []
            add.Addon = lambda i: opened.append(i) or types.SimpleNamespace(getSetting=lambda k: self.hours)
            season.begins(info([49], *((n, '%d-02-01' % (1990 + n)) for n in range(1, 39))), today)
            self.assertEqual(opened, ['plugin.video.pov'], 'a long series opens the settings of POV once, not for every season')
            self.assertEqual(season.begins(info([213], (4, '2027-03-01'), (3, '2027-01-10')), today), ('3', 'מתחילה בעוד 15 ימים'), 'the nearest one')
            for nothing in ({}, {'season_data': None}, {'season_data': [None, 'x', {}]}, {'season_data': [{'season_number': 2, 'air_date': 'soon'}], 'extra_info': None}):
                self.assertEqual(season.begins(nothing, today), ('', ''))
        self.assertEqual(date(2026, 12, 31).weekday(), 3)

    def forget(self, *names):
        for n in names:          # (another test may have brought them from another folder, or without a Kodi beside them)
            sys.modules.pop(n, None)

    def test_the_gold_line_over_a_series_has_the_same_day_as_the_rest_of_the_home(self):
        today = datetime.date(2026, 12, 26)
        add, k = types.ModuleType('xbmcaddon'), types.ModuleType
        add.Addon = lambda i: types.SimpleNamespace(getSetting=lambda key: '0')
        with mock.patch.dict(sys.modules, xbmcaddon=add, xbmc=k('xbmc'), xbmcgui=mock.MagicMock()), mock.patch.object(sys, 'path', [str(SKIN / 'scripts')] + sys.path), \
                mock.patch.object(sys, 'dont_write_bytecode', True):          # (nothing may stay in the skin's folder)
            self.forget('shelf21', 'out5')
            shelf, out = importlib.import_module('shelf21'), importlib.import_module('out5')

            def at(day, kind='next', networks=(49,), episode=5):
                day = str(today + datetime.timedelta(days=day))
                info = {'extra_info': {'povil_networks': list(networks), kind + '_episode_to_air': {'season_number': 2, 'episode_number': episode, 'air_date': day}}, 'season_data': [], 'total_aired_eps': 30}
                raw = {kind + '_episode_to_air': {'season_number': 2, 'episode_number': episode, 'air_date': day}, 'networks': [{'id': n} for n in networks]}
                return shelf.calendar(info, {(1, 1)}, today), out.told('tvshow', out.series(raw), today)
            for day, kind, networks, line, home in (
                    (0, 'next', (49,), 'פרק חדש מחר', 'מחר'), (1, 'next', (49,), 'פרק חדש בעוד יומיים', 'מחרתיים'), (0, 'next', (213,), 'פרק חדש היום', 'היום'), (1, 'next', (213,), 'פרק חדש מחר', 'מחר'),
                    (0, 'last', (49,), 'פרק חדש מחר', 'מחר'), (-1, 'next', (49,), 'פרק חדש היום', 'היום')):
                with self.subTest(day=day, kind=kind, networks=networks):
                    got, says = at(day, kind, networks)
                    self.assertEqual((got.get('next'), says[1:3]), (line, ('פרק חדש', home)))
                    self.assertNotIn('recent', got)
            for day, networks, line in ((-1, (49,), 'היום'), (-2, (49,), '25.12'), (0, (213,), 'היום'), (-1, (213,), '25.12'), (-6, (213,), '20.12')):
                with self.subTest(day=day, networks=networks):
                    got, says = at(day, 'last', networks)
                    self.assertEqual((got.get('recent'), got.get('next')), ('עלה פרק חדש   ·   ' + line, None))
            self.assertEqual(at(-1, 'last')[1][1:3], ('יש פרק חדש', 'מהיום'))
            self.assertEqual(at(-9, 'last', (213,))[0].get('recent'), None)
            self.assertEqual(at(3, 'next', (213,), 1)[0]['next'], 'עונה 2 בעוד 3 ימים')

    def test_a_film_seen_at_night_is_not_loud_in_an_older_look(self):
        packs = sorted((SKIN / 'looks').glob('*.zip'))
        self.assertGreaterEqual(len(packs), 3)
        for pack in packs:
            with zipfile.ZipFile(pack) as z:
                timers = ET.parse(io.BytesIO(z.read('xml/Timers.xml'))).getroot()
            day = [t for t in timers.iter('timer') if t.findtext('name') == 'povil_day']
            self.assertEqual(len(day), 1, pack.name)
            self.assertIn('night5.py,day', day[0].findtext('onstart'))
            self.assertIn('Skin.HasSetting(Night5Was)', day[0].findtext('start'))
        self.assertIn("Skin.Reset(Night5)", (SKIN / 'scripts/look60.py').read_text(encoding='utf-8'))
        self.assertTrue((SKIN / 'scripts/night5.py').is_file())


if __name__ == '__main__':
    unittest.main()
