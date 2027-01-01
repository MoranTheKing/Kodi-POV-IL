"""A film that TMDb got the Hebrew for only after POV had kept it (Wizard 0.5.126; patches/pov_hebrew_later.py)."""
import importlib.util
import json
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from test_pov_air_time import patches

WIZARD = Path(__file__).resolve().parents[1] / 'plugin.program.kodipovilwizard'
spec = importlib.util.spec_from_file_location('pov_hebrew_later_test', WIZARD / 'resources/libs/patches/pov_hebrew_later.py')
later = importlib.util.module_from_spec(spec)
spec.loader.exec_module(later)

TODAY = date(2027, 1, 1)
ENGLISH = {'meta_language': 'he', 'title': 'The Only Living Pickpocket in New York', 'plot': 'A thief.', 'premiered': '2026-10-16', 'imdb_id': 'tt1', 'tvdb_id': 'None'}
HEBREW = dict(ENGLISH, title='הכייס האחרון בניו יורק', plot='גנב ותיק.')


class HowLong(unittest.TestCase):
    def test_a_title_in_hebrew_is_kept_as_pov_says(self):
        for meta in (HEBREW, dict(ENGLISH, meta_language='en'), {}):
            self.assertIsNone(later.days(meta, TODAY), meta)

    def test_half_a_translation_is_none(self):
        for half in (dict(HEBREW, plot=ENGLISH['plot']), dict(HEBREW, plot=None), dict(HEBREW, title=ENGLISH['title'])):
            self.assertEqual(later.days(half, TODAY), 3)

    def test_an_old_one_is_asked_less_often(self):
        for premiered, kept in (('2026-10-16', 3), ('2027-06-01', 3), ('2024-02-29', 30), ('1999-01-01', 30), (None, 3), ('', 3), ('2026', 3)):
            self.assertEqual(later.days(dict(ENGLISH, premiered=premiered), TODAY), kept, premiered)

    def test_never_longer_than_pov(self):
        for own, meta, kept in ((182, ENGLISH, 3), (1, ENGLISH, 1), (182, HEBREW, 182), (182, None, 182)):
            self.assertEqual(later.sooner(lambda today, given: own)(TODAY, meta), kept)


class InPov(unittest.TestCase):
    SOURCE = ('def movie_expiry(current_date, meta):\n\treturn 182\n\ndef tvshow_expiry(current_date, meta):\n\treturn 182\n\n%s'
              'def _adjust_total_aired_eps(meta, current_date):\n\treturn meta\n')

    def test_the_hook(self):
        import sys
        import types
        from unittest import mock
        entry = patches()['pov_hebrew_later']
        self.assertEqual((entry['target_file'], entry['action'], entry['marker']), ('resources/lib/indexers/metadata.py', 'prepend_before', later.MARK))
        self.assertIn(entry['anchor'], self.SOURCE)
        vfs = types.SimpleNamespace(translatePath=lambda path: str(WIZARD / path.split('plugin.program.kodipovilwizard/')[1]))
        for there in (True, False):
            scope = {}
            modules = {'xbmcvfs': vfs if there else None, 'pov_hebrew_later': None}
            if there:
                modules.pop('pov_hebrew_later')
            with mock.patch.dict(sys.modules, modules), mock.patch.object(sys, 'path', list(sys.path)):
                exec(self.SOURCE % (entry['hook'] + '\n'), scope)
            sys.modules.pop('pov_hebrew_later', None)
            self.assertEqual((scope['movie_expiry'](TODAY, ENGLISH), scope['tvshow_expiry'](TODAY, ENGLISH)), (3, 3) if there else (182, 182))
            self.assertEqual(scope['movie_expiry'](TODAY, HEBREW), 182)


class Once(unittest.TestCase):
    def setUp(self):
        room = tempfile.TemporaryDirectory()
        self.addCleanup(room.cleanup)
        self.folder, self.now = Path(room.name), datetime(2027, 1, 1, 12)
        con = sqlite3.connect(self.folder / 'metacache.db')
        con.execute('CREATE TABLE metadata (db_type text, tmdb_id text, imdb_id text, tvdb_id text, expires integer, meta text)')
        row = lambda kind, tmdb, days, meta: (kind, tmdb, '', '', int((self.now + timedelta(days=days)).timestamp()), meta if isinstance(meta, str) else json.dumps(meta))
        con.executemany('INSERT INTO metadata VALUES (?,?,?,?,?,?)', [
            row('movie', '1458099', 140, ENGLISH), row('movie', '2', 140, HEBREW), row('tvshow', '3', 100, ENGLISH), row('movie', '4', 2, ENGLISH),
            row('movie', '5', 20, dict(ENGLISH, premiered='2001-01-01')), row('movie', '6', 140, 'nonsense'), row('season', '7', 140, ENGLISH)])
        con.commit()
        con.close()

    def left(self):
        con = sqlite3.connect(self.folder / 'metacache.db')
        try:
            return [row[0] for row in con.execute('SELECT tmdb_id FROM metadata ORDER BY tmdb_id')]
        finally:
            con.close()

    def go(self, **more):
        return later.purge_once(str(self.folder), now=self.now, **more)

    def test_what_would_stay_in_english_for_months_is_asked_again(self):
        gone, said = [], []
        self.assertEqual(self.go(log=said.append, forget=gone.append), 2)
        self.assertEqual(self.left(), ['2', '4', '5', '6', '7'])
        self.assertEqual(gone[:2], ['pov_meta_movie_tmdb_id_1458099', 'pov_meta_movie_imdb_id_tt1'])
        self.assertEqual(len(said), 1)
        self.assertIsNone(self.go(), 'once')

    def test_not_before_the_hook_is_in_pov(self):
        """Or POV would keep them for half a year once more."""
        self.assertIsNone(self.go(ready=lambda: False))
        self.assertEqual(len(self.left()), 7)
        self.assertEqual(self.go(ready=lambda: True), 2)

    def test_where_pov_has_kept_nothing_yet(self):
        (self.folder / 'metacache.db').unlink()
        self.assertIsNone(self.go())
        self.assertFalse((self.folder / 'metacache.db').exists())


if __name__ == '__main__':
    unittest.main()
