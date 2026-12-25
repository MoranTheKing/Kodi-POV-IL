"""The hall's posters carry their places in the build's chart (Onyx 4.0.2).

Field (25 Dec 2026, a photo of the television): poster 02 said "3 in the build's chart", 04 said 7 and 05 said 8. POV opens a
series of one season straight on its episodes, so its row has another address; the hall, the ideas for tonight and the
calendar passed over it, and everything after it moved up by one. In all three looks."""
import importlib.util
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from onyx_looks import opened

SKIN = Path(__file__).resolve().parents[1] / 'skin.povil.onyx'
POV = 'plugin://plugin.video.pov/?'
SEASONS = POV + 'mode=build_season_list&tmdb_id=%d'
ONE_SEASON = POV + 'mode=build_episode_list&tmdb_id=%d&season=all'
SMART = POV + 'mode=smart_play_media&tmdb_id=%d'
FILM = POV + 'mode=play_media&mediatype=movie&tmdb_id=%d'
LOOKS = ('living', 'onyx3', 'classic')


def script(look, name):
    """A script of one of the looks: its own when it has one (an older look brings only what differs)."""
    folders = [str(SKIN / 'scripts')] if look == 'living' else [str(opened(look) / 'scripts'), str(SKIN / 'scripts')]
    path = next(p for p in (Path(f) / (name + '.py') for f in folders) if p.is_file())
    stubs = {n: mock.MagicMock() for n in ('xbmc', 'xbmcgui', 'xbmcvfs', 'xbmcaddon')
             + (('memory51', 'studio_core21') if name == 'cinema51' else ())}
    stubs['xbmcgui'].WindowXMLDialog = object
    before = set(sys.modules)
    with mock.patch.object(sys, 'dont_write_bytecode', True), mock.patch.object(sys, 'path', folders + sys.path), \
            mock.patch.dict(sys.modules, stubs):
        for file in Path(folders[-1]).glob('*.py'):
            if file.stem not in stubs:
                sys.modules.pop(file.stem, None)
        spec = importlib.util.spec_from_file_location('chart_' + look + '_' + name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    for left in set(sys.modules) - before:
        if (Path(folders[-1]) / (left + '.py')).is_file():
            sys.modules.pop(left, None)
    return module


class Rows:
    """What the hall asks its helper: a row of the home, one title after the other."""
    def __init__(self, titles, community=True, rtl=''):
        self.titles, self.community, self.rtl = titles, community, rtl

    def count(self, slot):
        return len(self.titles)

    def prefix(self, slot, i):
        return '%d.%d.' % (slot, i)

    def get(self, label):
        slot, i, what = label.split('.', 2)
        d = self.titles[int(i)]
        return {'Property(povil_rank)': d.get('rank', ''), 'Property(povil_rtl)': self.rtl}.get(what, '')

    def title(self, label):
        d = self.titles[int(label.split('.')[1])]
        return None if d.get('gone') else {'kind': d.get('kind', 'tvshow'), 'title': d['name'], 'rating': '8.1'}

    def clean(self, text):
        return text

    def allowed(self):
        return True

    def p(self, name):
        return '1' if self.community else ''


class OneSeason(unittest.TestCase):
    def test_a_series_of_one_season_is_a_series(self):
        said = {'Title': 'סדרה', 'Art(poster)': 'poster.jpg', 'Duration(mins)': '50'}
        for look in LOOKS:
            onyx21 = script(look, 'onyx21')
            for path, kind in ((SEASONS % 5, 'tvshow'), (ONE_SEASON % 5, 'tvshow'), (SMART % 5, 'tvshow'),
                               (FILM % 5, 'movie'),
                               # the episodes of a season inside a series are no title of their own, and neither is any other page
                               (POV + 'mode=build_episode_list&tmdb_id=5&season=2', None), (POV + 'mode=build_tvshow_list&tmdb_id=5', None),
                               ('plugin://other/?mode=build_season_list&tmdb_id=5', None)):
                values = dict(said, FolderPath=path)
                with mock.patch.object(onyx21, 'get', lambda label: values.get(label, '')):
                    found = onyx21.title('')
                self.assertEqual(kind, found and found['kind'], (look, path))
                if found:
                    self.assertEqual(('5', 'סדרה'), (found['num'], found['title']))

    def test_the_calendar_waits_for_it_too(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'favourites.xml').write_text('<favourites>%s</favourites>' % ''.join(
                '<favourite name="%d">ActivateWindow(10025,"%s",return)</favourite>' % (n, address.replace('&', '&amp;'))
                for n, address in enumerate((SEASONS % 11, ONE_SEASON % 12, POV + 'mode=build_episode_list&tmdb_id=13&season=1',
                                             FILM % 14, SMART % 15))), encoding='utf-8')
            for look in LOOKS:
                lineup40 = script(look, 'lineup40')
                self.assertEqual([('11', '0'), ('12', '1'), ('15', '4')], list(lineup40.kodi_shows(Path(folder))), look)


class TheHall(unittest.TestCase):
    def looks(self):
        ratings = mock.patch.dict(sys.modules, badges23=mock.MagicMock())      # (the hall asks for it with every row)
        ratings.start()
        self.addCleanup(ratings.stop)
        return [(look, script(look, 'cinema51')) for look in LOOKS]

    def screen(self, cinema51, items, mode='home'):
        """The window itself, as far as its numbers go."""
        screen = cinema51.Cinema.__new__(cinema51.Cinema)
        screen.items, screen.mode = items, mode
        return [screen.number(j) for j in range(len(items))]

    def chart(self, **more):
        chart = [{'name': 'n%d' % k, 'rank': str(k)} for k in range(1, 11)]
        for k, change in more.items():
            chart[int(k[1:]) - 1].update(change)
        return chart

    def test_the_number_at_a_poster_is_the_number_in_its_medal(self):
        for look, cinema51 in self.looks():
            for seed in range(6):
                chart = self.chart()
                random.Random(seed).shuffle(chart)           # (the row stands from right to left, whatever comes first in it)
                items = cinema51.home(Rows(chart), 'tvshow')
                self.assertEqual(['n%d' % k for k in range(1, 11)], [d['title'] for d in items], look)
                self.assertEqual(list(range(1, 11)), self.screen(cinema51, items), look)
                self.assertEqual([str(k) for k in range(1, 11)], [d['rank'] for d in items], look)

    def test_a_title_that_cannot_be_shown_moves_nobody(self):
        for look, cinema51 in self.looks():
            items = cinema51.home(Rows(self.chart(_1={'gone': 1}, _4={'gone': 1})), 'tvshow')
            self.assertEqual([2, 3, 5, 6, 7, 8, 9, 10], self.screen(cinema51, items), look)
            self.assertEqual(self.screen(cinema51, items), [int(d['rank']) for d in items], look)

    def test_a_row_the_viewer_chose_has_no_places(self):
        mine = [{'name': 'a'}, {'name': 'b', 'rank': '7'}, {'name': 'c'}]
        for look, cinema51 in self.looks():
            items = cinema51.home(Rows(mine, community=False), 'tvshow')
            self.assertEqual((['a', 'b', 'c'], [1, 2, 3], ['', '', '']),
                             ([d['title'] for d in items], self.screen(cinema51, items), [d['rank'] for d in items]), look)
            # a row that is drawn from the right begins at its right end
            items = cinema51.home(Rows(mine, community=False, rtl='1'), 'tvshow')
            self.assertEqual((['c', 'b', 'a'], [1, 2, 3]), ([d['title'] for d in items], self.screen(cinema51, items)), look)

    def test_a_journey_counts_its_own_stops(self):
        for look, cinema51 in self.looks():
            items = cinema51.home(Rows(self.chart(_1={'gone': 1})), 'tvshow')
            self.assertEqual(list(range(1, 10)), self.screen(cinema51, items, mode='route'), look)


if __name__ == '__main__':
    unittest.main()
