"""Next-episode reads stay fresh, scoped, complete and equivalent to native SQL."""
from contextlib import closing
import importlib.util
from pathlib import Path
import random
import sqlite3
import tempfile
import threading
import time
from types import MappingProxyType, SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / 'plugin.program.kodipovilwizard/resources/libs/patches'


def load(name):
    spec = importlib.util.spec_from_file_location('next_tests_' + name, PATCHES / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


next_history = load('pov_next_history')
history = load('pov_watch_history')


class NextHistoryQueryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'watched.db'
        self.connections = []
        self.dropped = set()
        self.indicators = []
        self.make_schema()

    def make_schema(self, suffix='UNIQUE(db_type,media_id,season,episode)', extra=''):
        with closing(sqlite3.connect(self.path)) as c:
            c.execute('DROP TABLE IF EXISTS watched_status')
            c.execute('CREATE TABLE watched_status(db_type TEXT, media_id TEXT, season INTEGER, '
                      'episode INTEGER, last_played TEXT, title TEXT' + extra + ', ' + suffix + ')')

    def connect(self, indicator):
        self.indicators.append(indicator)
        c = sqlite3.connect(self.path)
        self.connections.append(c)
        return c

    def native(self):
        return dict(get_dropped_info_tv=lambda indicator: self.dropped.copy(),
                    _database_connect=self.connect, set_PRAGMAS=lambda c: c.cursor())

    def insert(self, rows):
        with closing(sqlite3.connect(self.path)) as c:
            c.executemany('INSERT OR REPLACE INTO watched_status VALUES (?,?,?,?,?,?)', rows)
            c.commit()

    def expected(self):
        with closing(sqlite3.connect(self.path)) as c:
            rows = c.execute(next_history.WINDOW_QUERY, ('episode',)).fetchall()
        # POV 6.12.04 reads 'id', 6.12.03 read 'media_ids': both keys.
        return [{'id': r[0], 'media_ids': {'tmdb': r[0]}, 'last_played': r[2], 'season': r[3], 'episode': r[4]}
                for r in rows if int(r[0]) not in self.dropped]

    def test_random_history_matches_all_native_rows_and_order(self):
        rng = random.Random(702)
        rows = [('episode', str(show), season, episode, str(rng.random()), 'Title')
                for show in range(1, 80) for season in range(1, 5) for episode in range(1, 9)]
        rows += [('movie', '1', 99, 99, '2099', 'Movie')]
        rng.shuffle(rows)
        self.insert(rows)
        self.dropped = {2, 8, 40}
        expected = self.expected()
        for indicator in (0, 1, 2):
            self.assertEqual(next_history.next_episodes(self.native(), indicator), expected)
        self.assertEqual(self.indicators, [0, 1, 2])
        for c in self.connections:
            with self.assertRaises(sqlite3.ProgrammingError): c.execute('SELECT 1')

    def test_times_that_cannot_be_read_do_not_replace_highest_native_episode(self):
        self.insert([('episode','9',2,3,'2000','Show'), ('episode','9',1,10,'2099','Show'),
                     ('episode','9',2,2,'2100','Show')])
        self.assertEqual(next_history.next_episodes(self.native(), 0), self.expected())
        self.assertEqual(self.expected()[0]['episode'], 3)

    def test_watch_unwatch_and_dropped_updates_are_immediate(self):
        self.insert([('episode','9',1,1,'a','Show')])
        self.assertEqual(next_history.next_episodes(self.native(), 0)[0]['episode'], 1)
        self.insert([('episode','9',1,2,'b','Show')])
        self.assertEqual(next_history.next_episodes(self.native(), 0)[0]['episode'], 2)
        with closing(sqlite3.connect(self.path)) as c:
            c.execute("DELETE FROM watched_status WHERE episode=2")
            c.commit()
        self.assertEqual(next_history.next_episodes(self.native(), 0)[0]['episode'], 1)
        self.dropped.add(9)
        self.assertEqual(next_history.next_episodes(self.native(), 0), [])
        self.dropped.clear()
        self.assertEqual(next_history.next_episodes(self.native(), 0)[0]['episode'], 1)

    def test_empty_history_is_not_persisted(self):
        self.assertEqual(next_history.next_episodes(self.native(), 0), [])
        self.insert([('episode','9',1,1,'a','Show')])
        self.assertEqual(next_history.next_episodes(self.native(), 0), self.expected())

    def test_legacy_schema_without_suitable_index_keeps_window_query(self):
        self.make_schema('UNIQUE(title, last_played)')
        self.insert([('episode','9',1,1,'a','Show'), ('episode','9',2,2,'b','Show')])
        with closing(sqlite3.connect(self.path)) as c:
            self.assertFalse(next_history._has_seek_index(c.cursor()))
        self.assertEqual(next_history.next_episodes(self.native(), 0), self.expected())

    def test_without_rowid_schema_falls_back_without_data_loss(self):
        with closing(sqlite3.connect(self.path)) as c:
            c.execute('DROP TABLE watched_status')
            c.execute('CREATE TABLE watched_status(db_type TEXT, media_id TEXT, season INTEGER, '
                      'episode INTEGER, last_played TEXT, title TEXT, '
                      'PRIMARY KEY(db_type,media_id,season,episode)) WITHOUT ROWID')
        self.insert([('episode','9',1,1,'a','Show'), ('episode','9',2,2,'b','Show')])
        self.assertEqual(next_history.next_episodes(self.native(), 0), self.expected())

    def test_null_episode_legacy_rows_retain_native_tie_choice(self):
        self.insert([('episode','9',None,None,'a','Show'), ('episode','9',None,None,'b','Show'),
                     ('episode','10',1,None,'c','Show'), ('episode','10',1,None,'d','Show'),
                     ('episode','11',None,7,'e','Show'), ('episode','11',2,1,'f','Show')])
        self.assertEqual(next_history.next_episodes(self.native(), 0), self.expected())

    def test_custom_descending_index_retains_native_query(self):
        self.make_schema('UNIQUE(db_type,media_id,season DESC,episode DESC)')
        self.insert([('episode','9',None,None,'a','Show'), ('episode','9',None,None,'b','Show')])
        with closing(sqlite3.connect(self.path)) as c:
            self.assertFalse(next_history._has_seek_index(c.cursor()))
        self.assertEqual(next_history.next_episodes(self.native(), 0), self.expected())

    def test_shadow_rowid_retains_native_query(self):
        self.make_schema(extra=', rowid INTEGER')
        with closing(sqlite3.connect(self.path)) as c:
            c.execute('INSERT INTO watched_status VALUES (?,?,?,?,?,?,?)',
                      ('episode','9',1,1,'a','Show',99))
            c.commit()
            self.assertFalse(next_history._has_seek_index(c.cursor()))
        self.assertEqual(next_history.next_episodes(self.native(), 0), self.expected())

    def test_read_does_not_change_history_or_schema(self):
        self.insert([('episode','9',1,1,'a','Show')])
        with closing(sqlite3.connect(self.path)) as c:
            schema = c.execute('SELECT type,name,sql FROM sqlite_master ORDER BY name').fetchall()
            rows = c.execute('SELECT * FROM watched_status').fetchall()
        next_history.next_episodes(self.native(), 0)
        with closing(sqlite3.connect(self.path)) as c:
            self.assertEqual(c.execute('SELECT type,name,sql FROM sqlite_master ORDER BY name').fetchall(), schema)
            self.assertEqual(c.execute('SELECT * FROM watched_status').fetchall(), rows)

    def test_native_error_is_propagated_and_connection_is_closed(self):
        with closing(sqlite3.connect(self.path)) as c: c.executescript('DROP TABLE watched_status; CREATE TABLE watched_status (other)')
        with self.assertRaises(sqlite3.OperationalError): next_history.next_episodes(self.native(), 0)
        with self.assertRaises(sqlite3.ProgrammingError): self.connections[-1].execute('SELECT 1')

    def test_one_row_without_a_show_does_not_empty_the_whole_list(self):
        self.insert([('episode','not-a-number',1,1,'a','Show'), ('episode','9',1,1,'a','Show')])
        self.assertEqual([row['id'] for row in next_history.next_episodes(self.native(), 0)], ['9'])

    def test_existing_index_is_used_for_per_show_lookup(self):
        with closing(sqlite3.connect(self.path)) as c:
            self.assertTrue(next_history._has_seek_index(c.cursor()))
            plans = [r[3] for r in c.execute('EXPLAIN QUERY PLAN ' + next_history.SEEK_QUERY,
                                            ('episode','episode')).fetchall()]
        self.assertTrue(any('SEARCH history USING' in r for r in plans), plans)


class ConstructorHistoryScopeTests(unittest.TestCase):
    def setUp(self):
        self.calls = 0
        class Cursor:
            def execute(inner, *args): return inner
            def fetchall(inner): return [('9','Show','now',1,1)]
        class Connection:
            def close(inner): pass
        def connect(indicator):
            self.calls += 1
            return Connection()
        self.native = dict(MappingProxyType=MappingProxyType,
                           GET_MOVIE_SHOW='SELECT %s FROM watched_status',
                           _database_connect=connect, set_PRAGMAS=lambda c: Cursor())
        def reader(indicator): return history.tv_history(self.native, indicator)
        self.reader = reader

    def construct(self, mode='build_next_episode', reader=None):
        reader = reader or self.reader
        class Native:
            def __init__(self, params): self.watched_info = reader(0)
        instance = Native.__new__(Native)
        history.next_constructor(instance, Native.__init__.__get__(instance), {'mode':mode}, reader)
        return instance.watched_info

    def test_only_explicit_next_constructor_skips_unused_read(self):
        result = self.construct()
        self.assertIsInstance(result, MappingProxyType)
        self.assertEqual(dict(result), {})
        self.assertEqual(self.calls, 0)
        result = self.reader(0)
        self.assertEqual(result['9'], (('9','Show','now',1,1),))
        self.assertEqual(self.calls, 1)

    def test_other_episode_and_calendar_routes_keep_complete_history(self):
        for mode in ('build_in_progress_episode', 'build_episode_list', 'build_my_calendar_trakt'):
            self.assertIn('9', self.construct(mode))
        self.assertEqual(self.calls, 3)

    def test_scope_does_not_escape_to_another_thread_or_reader(self):
        results = []
        def reader(indicator):
            thread = threading.Thread(target=lambda: results.append(self.reader(0)))
            thread.start(); thread.join()
            return self.reader(0)
        self.construct(reader=reader)
        self.assertIn('9', results[0])
        self.assertEqual(self.calls, 2)
        self.assertIsNone(history._next_history.get())

    def test_a_ticket_can_only_skip_one_read(self):
        reader = self.reader
        class Native:
            def __init__(self, params): self.rows = (reader(0), reader(0))
        instance = Native.__new__(Native)
        history.next_constructor(instance, Native.__init__.__get__(instance),
                                 {'mode':'build_next_episode'}, reader)
        self.assertEqual(dict(instance.rows[0]), {})
        self.assertIn('9', instance.rows[1])
        self.assertEqual(self.calls, 1)

    def test_overridden_reader_and_failed_constructor_do_not_leak_scope(self):
        def broken(indicator): raise RuntimeError('overridden reader')
        with self.assertRaises(RuntimeError): self.construct(reader=broken)
        self.assertIsNone(history._next_history.get())
        self.assertIn('9', self.reader(0))


class PlaceTests(NextHistoryQueryTests):
    """After the episode watched last, not after the highest one (a viewer, 28 Dec 2026)."""
    # (the tests of the class above run once more with POV's table of places beside the history)

    DAY = 86400

    def make_schema(self, *args, **more):
        super().make_schema(*args, **more)
        with closing(sqlite3.connect(self.path)) as c:
            c.execute('CREATE TABLE IF NOT EXISTS progress (db_type text, media_id text, season integer, episode integer, resume_point text, '
                      'curr_time text, last_played text, resume_id integer, title text, unique(db_type, media_id, season, episode))')

    def at(self, days, local=False):
        stamp = 1_798_000_000 - days * self.DAY
        return (time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(stamp)) if local else
                time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(stamp)))

    def watch(self, *what, show='9', local=False):
        """(season, episode or episodes, days ago; of several the last one, a day each) ..."""
        rows = []
        for season, episodes, days in what:
            episodes = [episodes] if isinstance(episodes, int) else list(episodes)
            rows += [('episode', show, season, e, self.at(days + episodes[-1] - e, local), 'Show') for e in episodes]
        self.insert(rows)

    def begin(self, season, episode, percent, days, show='9'):
        with closing(sqlite3.connect(self.path)) as c:
            c.execute('INSERT OR REPLACE INTO progress VALUES ("episode", ?, ?, ?, ?, "0", ?, 0, "")', (show, season, episode, percent, self.at(days)))
            c.commit()

    def place(self, show='9', seasons=None):
        native = self.native()
        if seasons:
            native.update(settings=SimpleNamespace(metadata_user_info=dict), get_datetime=lambda: None, metadata=SimpleNamespace(
                tvshow_meta=lambda item, *more: {'season_data': [{'season_number': n, 'episode_count': c} for n, c in seasons.items()]}))
        row = next(r for r in next_history.next_episodes(native, 1) if r['id'] == show)
        return row['season'], row['episode'], row['last_played']

    def test_the_usual_way_is_povs_own(self):
        self.watch((1, range(1, 11), 40), (2, range(1, 5), 1))
        self.assertEqual(self.place(), (2, 4, self.at(1)))
        self.assertEqual(next_history.next_episodes(self.native(), 1), self.expected())

    def test_one_far_ahead_marked_by_mistake_does_not_hold_the_show(self):
        self.watch((3, 10, 5), (1, range(1, 6), 0))
        self.assertEqual(self.place(), (1, 5, self.at(0)))
        self.watch((3, 10, 5), show='10')
        self.insert([('episode', '10', 1, e, self.at(0 + e / 86400), '') for e in range(1, 6)])
        self.assertEqual(self.place('10')[:2], (1, 5))              # (a season in one go: the highest of them)

    def test_somebody_looked_again_at_an_old_one(self):
        self.watch((1, range(1, 11), 300), (2, range(1, 8), 4))
        self.watch((1, 3, 0))
        self.assertEqual(self.place(), (2, 7, self.at(0)))          # the place stays; the show was watched today
        self.watch((1, 8, .1))
        self.assertEqual(self.place()[:2], (2, 7))

    def test_out_of_order_on_one_evening(self):
        self.watch((1, range(1, 11), 1))
        self.insert([('episode', '9', 1, 12, self.at(.3), ''), ('episode', '9', 1, 11, self.at(.2), '')])
        self.assertEqual(self.place()[:2], (1, 12))

    def test_a_show_watched_again_from_its_beginning(self):
        self.watch((1, range(1, 11), 300), (2, range(1, 9), 280))
        self.watch((1, 1, 1))
        self.assertEqual(self.place()[:2], (2, 8))                  # one alone may be a look
        self.watch((1, 2, 0))
        self.assertEqual(self.place()[:2], (1, 2))
        self.watch((1, range(3, 11), -8))
        self.assertEqual(self.place(seasons={1: 10, 2: 8})[:2], (1, 10))        # and on into the second season
        self.watch((2, 1, -9))
        self.assertEqual(self.place(seasons={1: 10, 2: 8})[:2], (2, 1))

    def test_two_looked_at_again_soon_after_are_no_new_beginning(self):
        self.insert([('episode', '9', 1, e, self.at(2 - e / 48), '') for e in range(1, 11)])       # ten on one day
        self.insert([('episode', '9', 1, e, self.at(.5 - e / 48), '') for e in (1, 2)])
        self.assertEqual(self.place()[:2], (1, 10))

    def test_a_season_marked_in_one_go_is_no_watching_again(self):
        self.watch((1, range(1, 11), 300), (2, range(1, 9), 20))
        self.insert([('episode', '9', 1, e, self.at(0 + e / 86400), '') for e in range(1, 11)])
        self.assertEqual(self.place(seasons={1: 10, 2: 8})[:2], (2, 8))

    def test_an_import_in_any_order(self):
        rows = [('episode', '9', s, e, self.at(random.Random(s * 100 + e).random() * 300 / 86400), '') for s in (1, 2, 3) for e in range(1, 9) if (s, e) != (2, 5)]
        self.insert(rows)
        self.assertEqual(self.place()[:2], (3, 8))

    def test_the_end_of_a_season_and_a_gap(self):
        self.watch((2, range(1, 7), 300), (1, range(1, 6), 0))
        self.assertEqual(self.place(seasons={1: 10, 2: 6})[:2], (1, 5))         # five of ten: the sixth
        self.assertEqual(self.place(seasons={1: 5, 2: 6})[:2], (1, 5))          # five of five, two in a row: watched again
        self.watch((1, 5, 0), (1, range(1, 5), 400))
        self.assertEqual(self.place(seasons={1: 5, 2: 6})[:2], (2, 6))          # five of five, only that one again
        self.assertEqual(self.place()[:2], (2, 6))                              # nobody knows how many
        self.watch((2, range(1, 7), 2), (1, range(1, 6), 0), show='10')
        self.assertEqual(self.place('10', {1: 10, 2: 6})[:2], (1, 5))           # the sixth was never watched, though the season after it was
        self.watch((1, 8, 2), show='10')
        self.assertEqual(self.place('10')[:2], (1, 5))                          # ...nor when nobody knows how many: there is an eighth
        for show, more in (('11', ()), ('12', ((1, 8, 400),))):                 # the same, and the four before it were long ago
            self.watch((1, range(1, 5), 400), *more, (2, range(1, 7), 300), (1, 5, 0), show=show)
            self.assertEqual(self.place(show, None if more else {1: 10, 2: 6})[:2], (1, 5))

    def test_one_without_a_time_is_watched_all_the_same(self):
        self.watch((1, range(1, 5), 0))
        self.insert([('episode', '9', 1, 5, '', ''), ('episode', '9', 1, 6, None, '')])
        self.assertEqual(self.place(), (1, 6, self.at(0)))

    def test_specials_and_the_time_of_the_device(self):
        self.watch((0, range(1, 4), 0))
        self.assertEqual(self.place()[:2], (0, 3))
        self.watch((1, range(1, 4), 5))
        self.assertEqual(self.place()[:2], (1, 3))
        self.watch((4, 1, 8), (2, range(1, 4), 0), show='10', local=True)
        self.assertEqual(self.place('10'), (2, 3, self.at(0, True)))
        self.assertEqual(next_history._epoch(self.at(0, True)), next_history._epoch(self.at(0)))
        self.assertEqual(next_history._epoch('2026-12-29T02:35:07Z'), next_history._epoch('2026-12-29T02:35:07.000Z'))

    def test_an_episode_begun_last_is_the_place(self):
        self.watch((1, range(1, 5), 3))
        self.begin(1, 7, 40, 1)
        self.assertEqual(self.place(), (1, 6, self.at(1)))          # POV adds one: the seventh, where it was left
        self.watch((1, 5, 0))
        self.assertEqual(self.place(), (1, 5, self.at(0)))          # watched another one since
        self.begin(1, 6, 1.2, -1)
        self.assertEqual(self.place(), (1, 5, self.at(0)))          # opened for half a minute
        self.begin(1, 6, 96, -1)
        self.assertEqual(self.place(), (1, 6, self.at(-1)))         # seen to its credits
        self.begin(2, 1, '', -2); self.begin(2, 2, None, -2)
        self.assertEqual(self.place(), (1, 6, self.at(-1)))
        self.begin(0, 4, 40, -3); self.begin(0, 4, 40, -3, show='10')
        self.assertEqual(self.place(), (1, 6, self.at(-1)))         # a special: POV never notes that it was seen, it would stay for ever
        self.assertEqual([row['id'] for row in next_history.next_episodes(self.native(), 1)], ['9'])

    def test_a_show_that_was_only_begun(self):
        self.watch((1, 1, 3))
        self.begin(1, 1, 30, 1, show='10'); self.begin(1, 2, 30, 2, show='10')
        self.begin(1, 1, 95, 1, show='11'); self.begin(1, 1, 30, 1, show='12'); self.begin(1, 1, 30, 1, show='None'); self.begin(1, 0, 30, 1, show='13')
        self.dropped = {12}
        rows = next_history.next_episodes(self.native(), 1)
        self.assertEqual([(r['id'], r['season'], r['episode'], r['media_ids']) for r in rows],
                         [('9', 1, 1, {'tmdb': '9'}), ('10', 1, 0, {'tmdb': '10'}), ('11', 1, 1, {'tmdb': '11'})])

    def test_a_history_without_the_table_of_places(self):
        self.watch((3, 10, 5), (1, range(1, 6), 0))
        with closing(sqlite3.connect(self.path)) as c: c.execute('DROP TABLE progress')
        self.assertEqual(self.place()[:2], (1, 5))

    def test_a_fault_of_ours_leaves_povs_rows(self):
        self.watch((3, 10, 5), (1, range(1, 6), 0))
        for name in ('_place', '_places'):
            with patch.object(next_history, name, side_effect=KeyError('a fault')):
                self.assertEqual(next_history.next_episodes(self.native(), 1), self.expected())

    def test_a_new_device_whose_tables_are_not_there_yet(self):
        """The home asks for its row before POV's service has made the tables: an empty row, no error."""
        native = dict(self.native(), _database_connect=lambda indicators: sqlite3.connect(':memory:'))
        self.assertEqual(next_history.next_episodes(native, 2), [])


if __name__ == '__main__': unittest.main()
